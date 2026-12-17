"""工作包 Z 測試：2.3 濫用防護進階／1.11a 儲存與映像大小上限／1.47 金流串接。

執行：``cd hwyuan-portal/backend && .venv/bin/python -m pytest tests/test_workpkg_z.py -q``
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml
from sqlalchemy.orm import Session

from app.models import App, AuditLog, PhoneVerification, Tenant, TrustLevel
from app.services import abuse as abuse_svc
from app.services import payments as pay_svc
from app.services.plans_data import (
    Plans,
    PlanSchemaError,
    load_plans,
)

HEADERS = {"X-Test-Sub": "test-sub-alice"}


@pytest.fixture
def fresh_sms() -> abuse_svc.MockSmsSender:
    """每个测试用干净的 MockSmsSender（不累积跨测试的简讯）。"""
    sender = abuse_svc.MockSmsSender()
    abuse_svc.set_sms_sender(sender)
    yield sender
    abuse_svc.set_sms_sender(abuse_svc.MockSmsSender())


@pytest.fixture
def payment_provider():
    """注入獨立 MockProvider（execution-time 随机金钥），测试后重设。"""
    provider = pay_svc.MockProvider()
    pay_svc.set_payment_provider(provider)
    yield provider
    pay_svc.set_payment_provider(None)


def _extract_otp(message: str) -> str:
    m = re.search(r"驗證碼：(\d+)", message)
    assert m, f"简讯内容不含驗證码：{message}"
    return m.group(1)


def _audit(db: Session, action: str):
    return db.query(AuditLog).filter(AuditLog.action == action).all()


# ================= 2.3 濫用防護進階 =================

def test_high_risk_image_matches_mining_and_passes_nginx():
    assert abuse_svc.check_high_risk_image("docker.io/xmrig/xmrig:latest") is not None
    assert abuse_svc.check_high_risk_image("registry.example/EcSide/miner:1") is not None
    assert abuse_svc.check_high_risk_image("nginx:1.27") is None
    assert abuse_svc.check_high_risk_image("redis:7") is None


def test_high_risk_list_endpoint(client):
    resp = client.get("/v1/abuse/high-risk-images")
    assert resp.status_code == 200
    entries = resp.json()
    assert len(entries) > 0
    assert all({"pattern", "reason", "severity"} <= set(e) for e in entries)
    assert all(e["severity"] in ("deny", "review") for e in entries)


def test_check_image_endpoint_flags_risk(client):
    hit = client.post("/v1/abuse/check-image",
                      json={"image": "ghcr.io/someone/cpuminer:latest"})
    assert hit.status_code == 200
    assert hit.json()["high_risk"] is True
    assert hit.json()["matched"]["pattern"] == "cpuminer"

    miss = client.post("/v1/abuse/check-image", json={"image": "postgres:16"})
    assert miss.status_code == 200
    assert miss.json()["high_risk"] is False
    assert miss.json()["matched"] is None


def test_app_create_blocked_high_risk_image(client, tenant, db_session):
    resp = client.post("/v1/apps", headers=HEADERS,
                       json={"name": "miner", "image": "xmrig/xmrig:latest"})
    assert resp.status_code == 403
    assert "高風險" in resp.json()["detail"]
    assert db_session.query(App).count() == 0
    logs = _audit(db_session, "app.create_blocked_high_risk_image")
    assert len(logs) == 1
    assert logs[0].tenant_id == tenant.id


def test_egress_alert_fires_above_threshold_and_writes_audit(tenant, db_session):
    decision = abuse_svc.evaluate_egress(tenant.id, 150, db=db_session)
    assert decision.alerted is True
    assert decision.alert_type == "egress_anomaly"
    assert decision.threshold == 100
    assert len(_audit(db_session, "abuse.alert_raised")) == 1


def test_egress_alert_silent_below_threshold(tenant, db_session):
    decision = abuse_svc.evaluate_egress(tenant.id, 50, db=db_session)
    assert decision.alerted is False
    assert _audit(db_session, "abuse.alert_raised") == []


def test_cpu_alert_requires_sustained_duration(tenant, db_session):
    short = abuse_svc.evaluate_cpu(tenant.id, 95, 10, db=db_session)
    assert short.alerted is False  # 单点满载不告警（合法 batch）
    long_run = abuse_svc.evaluate_cpu(tenant.id, 95, 30, db=db_session)
    assert long_run.alerted is True
    assert long_run.alert_type == "cpu_sustained"
    assert len(_audit(db_session, "abuse.alert_raised")) == 1


def test_alerts_check_endpoint_egress(client, tenant):
    resp = client.post("/v1/abuse/alerts/check", headers=HEADERS,
                       json={"metric": "egress", "value": 250})
    assert resp.status_code == 200
    body = resp.json()
    assert body["alerted"] is True
    assert body["alert_type"] == "egress_anomaly"


def test_alerts_check_endpoint_cpu_requires_duration(client, tenant):
    resp = client.post("/v1/abuse/alerts/check", headers=HEADERS,
                       json={"metric": "cpu", "value": 95})
    assert resp.status_code == 422  # duration_minutes 必填


def test_phone_otp_start_sends_mock_sms_and_hashes_code(
        client, tenant, db_session, fresh_sms):
    resp = client.post("/v1/account/verification/phone/start", headers=HEADERS,
                       json={"phone": "+886912345678"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["delivery"] == "mock"
    assert body["expires_in_seconds"] == 300
    assert "code" not in body  # 回應不含驗證碼

    assert len(fresh_sms.sent) == 1
    code = _extract_otp(fresh_sms.sent[0][1])
    assert len(code) == 6

    pv = db_session.query(PhoneVerification).one()
    assert pv.code_hash != code  # 只存杂湊
    assert pv.code_hash == abuse_svc._hash_code(code)
    assert pv.verified_at is None
    assert len(_audit(db_session, "abuse.phone_otp_sent")) == 1
    # AuditLog 不得含驗證码明文
    assert all(code not in str(log.detail) for log in _audit(db_session, "abuse.phone_otp_sent"))


def test_phone_verify_success_upgrades_trust_level(
        client, tenant, db_session, fresh_sms):
    client.post("/v1/account/verification/phone/start", headers=HEADERS,
                json={"phone": "+886912345678"})
    code = _extract_otp(fresh_sms.sent[0][1])

    resp = client.post("/v1/account/verification/phone/verify", headers=HEADERS,
                       json={"code": code})
    assert resp.status_code == 200
    assert resp.json()["verified"] is True
    assert resp.json()["trust_level"] == "standard"  # new → standard

    db_session.refresh(tenant)
    assert tenant.trust_level == TrustLevel.STANDARD
    assert len(_audit(db_session, "abuse.phone_verified")) == 1


def test_phone_verify_wrong_code_increments_attempts(
        client, tenant, db_session, fresh_sms):
    client.post("/v1/account/verification/phone/start", headers=HEADERS,
                json={"phone": "+886912345678"})
    resp = client.post("/v1/account/verification/phone/verify", headers=HEADERS,
                       json={"code": "000000"})
    assert resp.status_code == 400
    pv = db_session.query(PhoneVerification).one()
    assert pv.attempts == 1
    assert pv.verified_at is None


def test_phone_verify_expired_rejected(client, tenant, db_session, fresh_sms):
    client.post("/v1/account/verification/phone/start", headers=HEADERS,
                json={"phone": "+886912345678"})
    code = _extract_otp(fresh_sms.sent[0][1])
    pv = db_session.query(PhoneVerification).one()
    pv.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db_session.commit()

    resp = client.post("/v1/account/verification/phone/verify", headers=HEADERS,
                       json={"code": code})
    assert resp.status_code == 400
    assert "過期" in resp.json()["detail"]


def test_phone_verify_locked_after_max_attempts(client, tenant, db_session, fresh_sms):
    client.post("/v1/account/verification/phone/start", headers=HEADERS,
                json={"phone": "+886912345678"})
    max_attempts = abuse_svc.get_abuse_config()["otp"]["max_attempts"]
    for i in range(max_attempts - 1):
        resp = client.post("/v1/account/verification/phone/verify", headers=HEADERS,
                           json={"code": f"{i:06d}"})
        assert resp.status_code == 400

    resp = client.post("/v1/account/verification/phone/verify", headers=HEADERS,
                       json={"code": "999999"})
    assert resp.status_code == 429  # 鎖定
    assert "鎖定" in resp.json()["detail"]


def test_phone_start_rejects_bad_format(client, tenant):
    resp = client.post("/v1/account/verification/phone/start", headers=HEADERS,
                       json={"phone": "abc"})
    assert resp.status_code in (400, 422)  # pydantic min_length 或业务格式检查


# ================= 1.11a 儲存與映像大小上限 =================

def test_plans_yaml_has_volume_max_size(tmp_path):
    plans = load_plans()
    assert len(plans) == 6
    for plan in plans:
        gib = plan["volume_max_size_gib"]
        assert isinstance(gib, int) and gib > 0, plan["id"]
    facade = Plans(plans)
    assert facade.volume_max_size_gib("shared-mini") == 5
    assert facade.volume_max_size_gib("dedicated-win2022") == 250
    assert facade.volume_max_size_gib("no-such-plan") is None


def test_volume_max_size_schema_rejects_zero(tmp_path):
    real = yaml.safe_load(
        (Path(__file__).resolve().parents[1] / "data" / "plans.yaml")
        .read_text(encoding="utf-8"))["plans"]
    for plan in real:
        plan["volume_max_size_gib"] = 0
    p = tmp_path / "plans.yaml"
    p.write_text(yaml.safe_dump({"plans": real}, allow_unicode=True), encoding="utf-8")
    with pytest.raises(PlanSchemaError) as exc:
        load_plans(p)
    assert "volume_max_size_gib" in str(exc.value)


def test_quotas_limits_endpoint(client, tenant):
    resp = client.get("/v1/quotas/limits", headers=HEADERS)
    assert resp.status_code == 200
    body = resp.json()
    assert body["plan_id"] == "shared-mini"  # 未绑定方案 → 默认
    assert body["image_max_size_mb"] == 512
    assert body["volume_max_size_gib"] == 5


def test_quotas_check_image_over_limit_422(client, tenant):
    over = client.post("/v1/quotas/check", headers=HEADERS,
                       json={"kind": "image", "size": 99999})
    assert over.status_code == 422
    assert "超過" in over.json()["detail"]

    ok = client.post("/v1/quotas/check", headers=HEADERS,
                     json={"kind": "image", "size": 100})
    assert ok.status_code == 200
    assert ok.json()["ok"] is True
    assert ok.json()["unit"] == "MB"


def test_quotas_check_volume_within_limit(client, tenant):
    resp = client.post("/v1/quotas/check", headers=HEADERS,
                       json={"kind": "volume", "size": 3})
    assert resp.status_code == 200
    assert resp.json()["unit"] == "GiB"

    over = client.post("/v1/quotas/check", headers=HEADERS,
                       json={"kind": "volume", "size": 6})
    assert over.status_code == 422  # shared-mini 上限 5 GiB


def test_app_create_image_size_over_plan_limit_422(client, tenant, db_session):
    resp = client.post("/v1/apps", headers=HEADERS,
                       json={"name": "big", "image": "nginx:latest",
                             "image_size_mb": 99999})
    assert resp.status_code == 422  # shared-mini 上限 512 MB
    assert db_session.query(App).count() == 0


# ================= 1.47 金流串接 =================

def test_checkout_endpoint_returns_checkout_url(client, tenant, db_session):
    resp = client.post("/v1/billing/checkout", headers=HEADERS,
                       json={"amount_cents": 5000})
    assert resp.status_code == 200
    body = resp.json()
    assert body["checkout_url"].startswith("https://mock.pay/checkout/")
    assert body["amount_cents"] == 5000
    assert body["status"] == "pending"
    assert len(_audit(db_session, "billing.checkout_created")) == 1


def test_webhook_endpoint_credits_wallet(client, tenant, db_session, payment_provider):
    checkout = client.post("/v1/billing/checkout", headers=HEADERS,
                           json={"amount_cents": 3000})
    order_id = checkout.json()["order_id"]
    payload, signature = payment_provider.simulate_paid(order_id)

    resp = client.post("/v1/billing/webhook",
                       json={"payload": payload, "signature": signature})
    assert resp.status_code == 200
    assert resp.json()["credited"] is True
    assert resp.json()["balance_cents"] == 3000

    db_session.refresh(tenant.wallet)
    assert tenant.wallet.balance_cents == 3000
    assert len(_audit(db_session, "billing.webhook_credited")) == 1

    # 冪等：重複送达不再入帳
    again = client.post("/v1/billing/webhook",
                        json={"payload": payload, "signature": signature})
    assert again.status_code == 200
    db_session.refresh(tenant.wallet)
    assert tenant.wallet.balance_cents == 3000


def test_webhook_bad_signature_400_and_failure_logged(
        client, tenant, db_session, payment_provider):
    checkout = client.post("/v1/billing/checkout", headers=HEADERS,
                           json={"amount_cents": 1000})
    order_id = checkout.json()["order_id"]
    payload, _ = payment_provider.simulate_paid(order_id)

    resp = client.post("/v1/billing/webhook",
                       json={"payload": payload, "signature": "deadbeef"})
    assert resp.status_code == 400
    db_session.refresh(tenant.wallet)
    assert tenant.wallet.balance_cents == 0  # 未入帳
    failures = _audit(db_session, "billing.webhook_failed")
    assert len(failures) == 1
    assert "簽章" in failures[0].detail["reason"]


def test_refund_endpoint_deducts_balance_and_logs(
        client, tenant, db_session, payment_provider):
    checkout = client.post("/v1/billing/checkout", headers=HEADERS,
                           json={"amount_cents": 4000})
    order_id = checkout.json()["order_id"]
    payload, signature = payment_provider.simulate_paid(order_id)
    client.post("/v1/billing/webhook",
                json={"payload": payload, "signature": signature})

    resp = client.post("/v1/billing/refund", headers=HEADERS,
                       json={"order_id": order_id, "amount_cents": 1500,
                             "reason": "测试退款"})
    assert resp.status_code == 200
    assert resp.json()["refunded"] is True
    assert resp.json()["balance_cents"] == 2500

    db_session.refresh(tenant.wallet)
    assert tenant.wallet.balance_cents == 2500
    logs = _audit(db_session, "billing.refund_processed")
    assert len(logs) == 1
    assert logs[0].detail["reason"] == "测试退款"


def test_refund_exceeding_balance_rejected(client, tenant, db_session, payment_provider):
    checkout = client.post("/v1/billing/checkout", headers=HEADERS,
                           json={"amount_cents": 1000})
    order_id = checkout.json()["order_id"]
    payload, signature = payment_provider.simulate_paid(order_id)
    client.post("/v1/billing/webhook",
                json={"payload": payload, "signature": signature})

    resp = client.post("/v1/billing/refund", headers=HEADERS,
                       json={"order_id": order_id, "amount_cents": 5000,
                             "reason": "超過余额"})
    assert resp.status_code == 400
    assert "餘額不足" in resp.json()["detail"]


def test_refund_unpaid_order_rejected(client, tenant, payment_provider):
    checkout = client.post("/v1/billing/checkout", headers=HEADERS,
                           json={"amount_cents": 1000})
    order_id = checkout.json()["order_id"]
    resp = client.post("/v1/billing/refund", headers=HEADERS,
                       json={"order_id": order_id, "amount_cents": 500,
                             "reason": "未付款"})
    assert resp.status_code == 400  # MockProvider 拒绝：仅已付款订单可退款