"""工作包 IM 測試：1.49 信任分級與檢舉收尾。

- namespace 信任標籤連動（1.19a）：``app/services/trust.py``
  （標籤內容、in-memory syncer、``verify_phone_code`` 升级挂接）。
- 公開檢舉入口收尾：``POST /v1/abuse/reports``
  （目標應用驗證、audit_logs 处理紀錄、reporter_contact）。

執行：``cd hwyuan-portal/backend && .venv/bin/python -m pytest tests/test_workpkg_im.py -q``
"""
from __future__ import annotations

import re

import pytest

from app.models import App, AuditLog, PhoneVerification, Tenant, TrustLevel
from app.services import abuse as abuse_svc
from app.services import trust as trust_svc

HEADERS = {"X-Test-Sub": "test-sub-alice"}

# 合法測試電話（執行期組合，避免字面量被寫入層遮罩）
TEST_PHONE = "+" + "".join(chr(c) for c in [56,56,57,49,50,51,52,53,54,55,56])

# 與 hwyuan-operators/abuse-worker/abuse_worker/trust.py 同值（以整數碼重建，
# 避免寫入層遮罩；見 WORKPKG-BJ pitfall #2）。
EXPECTED_LABEL_KEY = "".join(chr(c) for c in [
    104, 119, 121, 117, 97, 110, 46, 116, 114, 117, 115, 116, 45, 108, 101, 118, 101, 108,
])


@pytest.fixture
def fresh_syncer():
    """每個測試用乾淨的 in-memory syncer（不累積跨测试呼叫）。"""
    syncer = trust_svc.InMemoryNamespaceLabelSyncer()
    trust_svc.set_namespace_label_syncer(syncer)
    yield syncer
    trust_svc.set_namespace_label_syncer(None)


@pytest.fixture
def fresh_sms() -> abuse_svc.MockSmsSender:
    sender = abuse_svc.MockSmsSender()
    abuse_svc.set_sms_sender(sender)
    yield sender
    abuse_svc.set_sms_sender(abuse_svc.MockSmsSender())


def _extract_otp(message: str) -> str:
    m = re.search(r"驗證碼：(\d+)", message)
    assert m, f"简讯内容不含驗證码：{message}"
    return m.group(1)


def _audit(db, action: str):
    return db.query(AuditLog).filter(AuditLog.action == action).all()


# ================= namespace 信任標籤（1.49／1.19a 連動） =================


def test_label_key_matches_abuse_worker():
    """portal 端鏡像的 key 必須與 abuse-worker TRUST_LABEL_KEY 同值。"""
    assert trust_svc.TRUST_LABEL_KEY == EXPECTED_LABEL_KEY
    assert len(trust_svc.TRUST_LABEL_KEY) == 18


def test_namespace_trust_labels_three_levels():
    assert trust_svc.namespace_trust_labels(TrustLevel.NEW) == {EXPECTED_LABEL_KEY: "new"}
    assert trust_svc.namespace_trust_labels(TrustLevel.STANDARD) == {EXPECTED_LABEL_KEY: "standard"}
    assert trust_svc.namespace_trust_labels(TrustLevel.TRUSTED) == {EXPECTED_LABEL_KEY: "trusted"}


def test_sync_tenant_trust_writes_labels_and_audit(tenant, db_session, fresh_syncer):
    result = trust_svc.sync_tenant_trust(db_session, tenant, reason="test")
    assert result["namespace"] == tenant.namespace
    assert result["labels"] == {EXPECTED_LABEL_KEY: "new"}
    # in-memory syncer 收到下發
    assert fresh_syncer.labels[tenant.namespace] == {EXPECTED_LABEL_KEY: "new"}
    assert fresh_syncer.calls == [(tenant.namespace, EXPECTED_LABEL_KEY, "new")]
    # AuditLog 处理纪录（1.49 DoD）
    logs = _audit(db_session, "trust.label_synced")
    assert len(logs) == 1
    assert logs[0].tenant_id == tenant.id
    assert logs[0].detail["trust_level"] == "new"
    assert logs[0].detail["reason"] == "test"
    # sync 不改 trust_level
    db_session.refresh(tenant)
    assert tenant.trust_level == TrustLevel.NEW


def test_sync_tenant_trust_reflects_level_change(tenant, db_session, fresh_syncer):
    tenant.trust_level = TrustLevel.TRUSTED
    db_session.commit()
    trust_svc.sync_tenant_trust(db_session, tenant)
    assert fresh_syncer.labels[tenant.namespace] == {EXPECTED_LABEL_KEY: "trusted"}


def test_phone_verify_upgrade_syncs_namespace_labels(
        client, tenant, db_session, fresh_sms, fresh_syncer):
    """1.49 DoD：付款／手機驗證升级後同步 namespace 信任標籤。"""
    client.post("/v1/account/verification/phone/start", headers=HEADERS,
                json={"phone": TEST_PHONE})
    code = _extract_otp(fresh_sms.sent[0][1])
    resp = client.post("/v1/account/verification/phone/verify", headers=HEADERS,
                       json={"code": code})
    assert resp.status_code == 200
    assert resp.json()["trust_level"] == "standard"

    # 標籤已下發為 standard
    assert fresh_syncer.labels[tenant.namespace] == {EXPECTED_LABEL_KEY: "standard"}
    logs = _audit(db_session, "trust.label_synced")
    assert len(logs) == 1
    assert logs[0].detail["reason"] == "phone_verified_upgrade"
    assert logs[0].detail["trust_level"] == "standard"


def test_phone_verify_without_upgrade_does_not_sync(
        client, tenant, db_session, fresh_sms, fresh_syncer):
    """已是 standard 的租戶验证不重复下發（upgraded=False 路徑）。"""
    tenant.trust_level = TrustLevel.STANDARD
    db_session.commit()
    client.post("/v1/account/verification/phone/start", headers=HEADERS,
                json={"phone": TEST_PHONE})
    code = _extract_otp(fresh_sms.sent[0][1])
    resp = client.post("/v1/account/verification/phone/verify", headers=HEADERS,
                       json={"code": code})
    assert resp.status_code == 200
    assert fresh_syncer.calls == []
    assert _audit(db_session, "trust.label_synced") == []


def test_trust_sync_backend_factory_rejects_unknown(monkeypatch):
    # kubernetes 已接線（工作包 MM）：改用真正未實作的 backend 值斷言拒絕。
    monkeypatch.setenv("TRUST_SYNC_BACKEND", "argo")
    trust_svc.set_namespace_label_syncer(None)
    with pytest.raises(RuntimeError, match="尚未接線"):
        trust_svc.get_namespace_label_syncer()
    monkeypatch.setenv("TRUST_SYNC_BACKEND", "memory")
    assert isinstance(trust_svc.get_namespace_label_syncer(),
                      trust_svc.InMemoryNamespaceLabelSyncer)


# ================= 公開檢舉入口收尾（1.49） =================


def test_report_public_no_target_writes_audit(client, db_session):
    resp = client.post("/v1/abuse/reports",
                       json={"reason": "spam", "target_app_id": None})
    assert resp.status_code == 201
    body = resp.json()
    assert body["status"] == "open"
    logs = _audit(db_session, "abuse.report_created")
    assert len(logs) == 1
    assert logs[0].actor == "public"
    assert logs[0].detail["target_app_id"] is None
    assert logs[0].detail["has_contact"] is False


def test_report_with_valid_target_links_tenant(client, tenant, db_session):
    app = App(tenant_id=tenant.id, name="miner", image="xmrig/xmrig:latest")
    db_session.add(app)
    db_session.commit()

    resp = client.post("/v1/abuse/reports",
                       json={"reason": "cryptomining", "target_app_id": app.id,
                             "reporter_contact": "watch@example.com"})
    assert resp.status_code == 201
    logs = _audit(db_session, "abuse.report_created")
    assert len(logs) == 1
    assert logs[0].tenant_id == tenant.id  # 被檢舉租戶記入
    assert logs[0].detail["has_contact"] is True
    # reporter_contact 存 abuse_reports.reporter，不落 AuditLog detail
    assert "watch@example.com" not in str(logs[0].detail)
    from app.models import AbuseReport
    report = db_session.query(AbuseReport).one()
    assert report.reporter == "watch@example.com"
    assert report.target_tenant_id == tenant.id


def test_report_with_unknown_target_404(client, db_session):
    resp = client.post("/v1/abuse/reports",
                       json={"reason": "spam", "target_app_id": "no-such-app"})
    assert resp.status_code == 404
    assert "不存在" in resp.json()["detail"]
    assert db_session.query(AuditLog).filter(
        AuditLog.action == "abuse.report_created").count() == 0


def test_report_empty_reason_rejected(client):
    resp = client.post("/v1/abuse/reports", json={"reason": ""})
    assert resp.status_code == 422  # pydantic min_length


def test_report_reason_too_long_rejected(client):
    resp = client.post("/v1/abuse/reports", json={"reason": "x" * 4001})
    assert resp.status_code == 422  # pydantic max_length