"""工作包 IZ 測試：2.3 濫用告警 SNS 串接（可插拔 notifier）。

執行：``cd hwyuan-portal/backend && .venv/bin/python -m pytest tests/test_workpkg_iz.py -q``

原則（與 WORKPKG-Z 相同）：
- 測試全程使用 fake notifier／fake SNS client，**不送任何外部請求**。
- 真 SNS 端對端驗證由 handoff 文件記錄（CLI publish 證據），不在 pytest 內。
"""
from __future__ import annotations

import json

import pytest
from sqlalchemy.orm import Session

from app.models import AuditLog, Tenant
from app.services import abuse as abuse_svc
from app.services import alerts as alerts_svc
from app.services import sns_boto
from app.services.sns_boto import BotoSnsNotifier, SnsPublishError

TOPIC = "arn:aws:sns:us-west-2:175827184138:hwyuan-abuse-alerts"


class FakeNotifier:
    def __init__(self):
        self.calls: list[tuple[str, str, dict]] = []

    def notify(self, alert_type, tenant_id, detail):
        self.calls.append((alert_type, tenant_id, detail))


class BrokenNotifier:
    def notify(self, alert_type, tenant_id, detail):
        raise RuntimeError("sns down")


class FakeSnsClient:
    """記錄 publish 參數；可注入例外模擬失敗。"""

    def __init__(self, fail: bool = False):
        self.published: list[dict] = []
        self.fail = fail

    def publish(self, **kwargs):
        if self.fail:
            raise RuntimeError("ThrottlingException")
        self.published.append(kwargs)
        return {"MessageId": "fake-message-id"}


@pytest.fixture
def fake_notifier():
    n = FakeNotifier()
    alerts_svc.set_alert_notifier(n)
    yield n
    alerts_svc.reset_alert_notifier()


# ================= notifier 介面 =================

def test_default_notifier_is_logging():
    alerts_svc.reset_alert_notifier()
    assert isinstance(alerts_svc.get_alert_notifier(),
                    alerts_svc.LoggingAlertNotifier)


def test_notify_alert_returns_true_on_success(fake_notifier):
    ok = alerts_svc.notify_alert("egress_anomaly", "t-1", {"value": 150})
    assert ok is True
    assert fake_notifier.calls == [("egress_anomaly", "t-1", {"value": 150})]


def test_notify_alert_swallows_notifier_failure():
    """best-effort：notifier 掛掉不得中斷主流程（回傳 False、不擲出）。"""
    alerts_svc.set_alert_notifier(BrokenNotifier())
    try:
        ok = alerts_svc.notify_alert("cpu_sustained", "t-1", {})
        assert ok is False
    finally:
        alerts_svc.reset_alert_notifier()


# ================= 告警評估接線 =================

def test_egress_alert_notifies_via_notifier(tenant, db_session, fake_notifier):
    decision = abuse_svc.evaluate_egress(tenant.id, 150, db=db_session)
    assert decision.alerted is True
    assert len(fake_notifier.calls) == 1
    alert_type, tid, detail = fake_notifier.calls[0]
    assert alert_type == "egress_anomaly"
    assert tid == tenant.id
    assert detail["tenant_id"] == tenant.id
    assert detail["threshold"] == 100


def test_below_threshold_does_not_notify(tenant, db_session, fake_notifier):
    decision = abuse_svc.evaluate_egress(tenant.id, 50, db=db_session)
    assert decision.alerted is False
    assert fake_notifier.calls == []


def test_cpu_alert_notifies(tenant, db_session, fake_notifier):
    decision = abuse_svc.evaluate_cpu(tenant.id, 95, 30, db=db_session)
    assert decision.alerted is True
    assert len(fake_notifier.calls) == 1
    assert fake_notifier.calls[0][0] == "cpu_sustained"


def test_audit_log_still_written_when_notifier_broken(tenant, db_session):
    """SNS 掛掉時 AuditLog 仍必須寫入（通知是 best-effort）。"""
    alerts_svc.set_alert_notifier(BrokenNotifier())
    try:
        decision = abuse_svc.evaluate_egress(tenant.id, 150, db=db_session)
        assert decision.alerted is True
        logs = db_session.query(AuditLog).filter(
            AuditLog.action == "abuse.alert_raised").all()
        assert len(logs) == 1
    finally:
        alerts_svc.reset_alert_notifier()


# ================= high-risk image 擋線通知 =================

def test_high_risk_image_block_notifies(client, tenant, db_session,
                                         fake_notifier):
    resp = client.post("/v1/apps",
                       headers={"X-Test-Sub": "test-sub-alice"},
                       json={"name": "miner", "image": "xmrig/xmrig:latest"})
    assert resp.status_code == 403
    assert any(c[0] == "high_risk_image_blocked" for c in fake_notifier.calls)
    hit = [c for c in fake_notifier.calls if c[0] == "high_risk_image_blocked"][0]
    assert hit[2]["pattern"]


# ================= BotoSnsNotifier（fake client，不打 AWS） =================

def test_boto_notifier_publishes_payload():
    fake = FakeSnsClient()
    notifier = BotoSnsNotifier(fake, TOPIC)
    notifier.notify("egress_anomaly", "t-1",
                    {"value": 150, "detail": "超過門檻"})
    assert len(fake.published) == 1
    kw = fake.published[0]
    assert kw["TopicArn"] == TOPIC
    assert kw["Subject"].startswith("[hwyuan abuse] egress_anomaly")
    body = json.loads(kw["Message"])
    assert body["value"] == 150
    assert kw["MessageAttributes"]["alert_type"]["StringValue"] == "egress_anomaly"
    assert kw["MessageAttributes"]["tenant_id"]["StringValue"] == "t-1"


def test_boto_notifier_subject_truncated_to_100():
    fake = FakeSnsClient()
    notifier = BotoSnsNotifier(fake, TOPIC)
    notifier.notify("x" * 120, "t-1", {})
    assert len(fake.published[0]["Subject"]) <= 100


def test_boto_notifier_wraps_client_error():
    fake = FakeSnsClient(fail=True)
    notifier = BotoSnsNotifier(fake, TOPIC)
    with pytest.raises(SnsPublishError):
        notifier.notify("egress_anomaly", "t-1", {})


def test_create_notifier_requires_valid_topic_arn():
    with pytest.raises(SnsPublishError):
        sns_boto.create_boto_sns_notifier(topic_arn="not-an-arn")
    with pytest.raises(SnsPublishError):
        sns_boto.create_boto_sns_notifier(topic_arn=None)


def test_create_notifier_injects_fake_client():
    fake = FakeSnsClient()
    n = sns_boto.create_boto_sns_notifier(topic_arn=TOPIC, sns_client=fake)
    assert isinstance(n, BotoSnsNotifier)
    assert n.topic_arn == TOPIC


# ================= apply_alert_backend 環境變數切換 =================

def test_apply_alert_backend_default_is_logging(monkeypatch):
    monkeypatch.delenv("ABUSE_ALERT_BACKEND", raising=False)
    used = sns_boto.apply_alert_backend()
    assert used == "logging"
    assert isinstance(alerts_svc.get_alert_notifier(),
                      alerts_svc.LoggingAlertNotifier)
    alerts_svc.reset_alert_notifier()


def test_apply_alert_backend_boto3_without_topic_falls_back(monkeypatch):
    """boto3 模式但缺 topic ARN → 降回 logging，不讓 app 起不來。"""
    monkeypatch.setenv("ABUSE_ALERT_BACKEND", "boto3")
    monkeypatch.delenv("ABUSE_ALERT_SNS_TOPIC_ARN", raising=False)
    used = sns_boto.apply_alert_backend()
    assert used == "logging(fallback)"
    assert isinstance(alerts_svc.get_alert_notifier(),
                      alerts_svc.LoggingAlertNotifier)
    alerts_svc.reset_alert_notifier()


def test_apply_alert_backend_boto3_with_topic_injects(monkeypatch):
    monkeypatch.setenv("ABUSE_ALERT_BACKEND", "boto3")
    monkeypatch.setenv("ABUSE_ALERT_SNS_TOPIC_ARN", TOPIC)
    # WORKPKG-BZ8：boto3 default chain 建 client 需要 region；測試環境不一定
    # 有 AWS_DEFAULT_REGION／~/.aws/config → monkeypatch 固定，避免 NoRegionError。
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-west-2")
    used = sns_boto.apply_alert_backend(topic_arn=TOPIC)
    # 未注入 fake client 時会走 boto3 default chain；此環境有 AWS 憑據，
    # 建立 client 不打 API，仅构造对象 → 应回 boto3。
    assert used == "boto3"
    assert isinstance(alerts_svc.get_alert_notifier(), BotoSnsNotifier)
    alerts_svc.reset_alert_notifier()


def test_alert_backend_from_env(monkeypatch):
    monkeypatch.setenv("ABUSE_ALERT_BACKEND", "boto3")
    assert sns_boto.alert_backend_from_env() == "boto3"
    monkeypatch.delenv("ABUSE_ALERT_BACKEND", raising=False)
    assert sns_boto.alert_backend_from_env() == "logging"