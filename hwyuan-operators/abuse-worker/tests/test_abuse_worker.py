"""abuse-worker 單元測試（任務 1.48 / 1.49），全部離線、無真實 AWS 呼叫。"""

import pytest

from abuse_worker import (
    AbuseWorker,
    Action,
    TrustLevel,
    TrustStateMachine,
    TrustTransitionError,
    classify_finding,
    parse_finding,
    parse_sns_envelope,
)
from tests import fixtures as F


# --- 1.48 finding 解析與判定 ---


def test_parse_finding_extracts_tenant_and_app():
    f = parse_finding(F.FINDING_CRYPTOMINING)
    assert f.finding_id == "finding-crypto-1"
    assert f.target.tenant_id == F.TENANT_A
    assert f.target.app_id == F.APP_A1
    assert f.severity == 8.0


def test_parse_sns_envelope_from_string():
    f = parse_sns_envelope(F.sns_envelope_str(F.FINDING_PORT_SCAN))
    assert f.finding_id == "finding-scan-1"
    assert f.target.tenant_id == F.TENANT_B


def test_classify_cryptomining_high_severity_disables_app():
    c = classify_finding(parse_finding(F.FINDING_CRYPTOMINING))
    assert c.action == Action.DISABLE_APP
    assert c.target.app_id == F.APP_A1


def test_classify_load_test_finding_is_ignored():
    """「壓測」fixture：測試 finding 不自動停用。"""
    c = classify_finding(parse_finding(F.FINDING_LOAD_TEST))
    assert c.action == Action.IGNORE


def test_classify_phone_test_finding_is_ignored():
    """「電話」fixture：測試 finding 不自動停用。"""
    c = classify_finding(parse_finding(F.FINDING_PHONE_TEST))
    assert c.action == Action.IGNORE


def test_classify_medium_severity_blocks():
    c = classify_finding(parse_finding(F.FINDING_PORT_SCAN))
    assert c.action == Action.BLOCK


def test_classify_low_severity_notifies():
    c = classify_finding(parse_finding(F.FINDING_LOW))
    assert c.action == Action.NOTIFY


def test_classify_pentest_notifies():
    c = classify_finding(parse_finding(F.FINDING_PENTEST))
    assert c.action == Action.NOTIFY


def test_classify_untagged_finding_notifies_for_manual_triage():
    c = classify_finding(parse_finding(F.FINDING_UNTAGGED))
    assert c.action == Action.NOTIFY
    assert c.target.tenant_id is None


def test_classify_repeat_violation_disables_tenant():
    f = parse_finding({**F.FINDING_CRYPTOMINING, "Resource": {"InstanceDetails": {"Tags": {"hwyuan.tenant-id": F.TENANT_A}}}})
    c = classify_finding(f, prior_violations=2)
    assert c.action == Action.DISABLE_TENANT


def test_classify_malicious_tenant_only_disables_tenant():
    f = parse_finding({**F.FINDING_CRYPTOMINING, "Resource": {"InstanceDetails": {"Tags": {"hwyuan.tenant-id": F.TENANT_A}}}})
    c = classify_finding(f, prior_violations=0)
    assert c.action == Action.DISABLE_TENANT


# --- 1.48 worker 整合 ---


def test_worker_executes_disable_app_hook():
    blocked, disabled = [], []
    w = AbuseWorker(
        block=lambda t: blocked.append(t),
        disable_app=lambda t: disabled.append(t),
    )
    rec = w.process_sns_message(F.sns_envelope(F.FINDING_CRYPTOMINING))
    assert rec.action == Action.DISABLE_APP
    assert disabled and disabled[0].app_id == F.APP_A1
    assert not blocked
    assert w._violations[F.TENANT_A] == 1


def test_worker_block_hook_and_violation_count():
    blocked = []
    w = AbuseWorker(block=lambda t: blocked.append(t))
    rec = w.process_sns_message(F.sns_envelope(F.FINDING_PORT_SCAN))
    assert rec.action == Action.BLOCK
    assert blocked and blocked[0].tenant_id == F.TENANT_B
    assert w._violations[F.TENANT_B] == 1


def test_worker_disable_tenant_permanently_demotes_trust():
    trust = TrustStateMachine()
    trust.verify_payment("t-x")
    trust.state("t-x").level = TrustLevel.TRUSTED
    w = AbuseWorker(trust=trust, disable_tenant=lambda t: None)
    detail = {**F.FINDING_CRYPTOMINING, "Resource": {"InstanceDetails": {"Tags": {"hwyuan.tenant-id": "t-x"}}}}
    rec = w.process_sns_message(F.sns_envelope(detail))
    assert rec.action == Action.DISABLE_TENANT
    assert trust.level("t-x") == TrustLevel.NEW
    assert trust.state("t-x").demoted_permanently


def test_worker_ignores_test_finding_without_side_effects():
    called = []
    w = AbuseWorker(
        notify=lambda m: called.append(("notify", m)),
        disable_app=lambda t: called.append(("disable", t)),
    )
    rec = w.process_sns_message(F.sns_envelope(F.FINDING_LOAD_TEST))
    assert rec.action == Action.IGNORE
    assert rec.executed == ["record_only"]
    assert not called


# --- 1.49 信任分級狀態機 ---


def test_trust_new_to_standard_on_payment_verified():
    t = TrustStateMachine()
    assert t.level("t1") == TrustLevel.NEW
    assert t.verify_payment("t1") == TrustLevel.STANDARD
    assert t.audit_log[-1].reason.startswith("付款驗證")


def test_trust_standard_to_trusted_requires_review_and_clean_days():
    t = TrustStateMachine()
    t.verify_payment("t1")
    with pytest.raises(TrustTransitionError):
        t.approve_review("t1")  # days_clean 不足
    t.advance_days_clean("t1", 30)
    assert t.approve_review("t1") == TrustLevel.TRUSTED


def test_trust_violation_demotes_trusted_to_standard():
    t = TrustStateMachine()
    t.verify_payment("t1")
    t.advance_days_clean("t1", 30)
    t.approve_review("t1")
    assert t.record_violation("t1") == TrustLevel.STANDARD


def test_trust_cumulative_violations_drop_to_new():
    t = TrustStateMachine()
    t.verify_payment("t1")
    t.advance_days_clean("t1", 30)
    t.approve_review("t1")
    t.record_violation("t1")  # trusted → standard
    assert t.record_violation("t1") == TrustLevel.NEW  # 累计 2 次…未達門檻
    assert t.level("t1") == TrustLevel.NEW


def test_trust_permanent_demotion_blocks_reupgrade():
    t = TrustStateMachine()
    t.verify_payment("t1")
    t.record_violation("t1", permanent=True)
    assert t.level("t1") == TrustLevel.NEW
    assert t.verify_payment("t1") == TrustLevel.NEW  # 永久降級後不自動回升


def test_trust_audit_log_records_transitions():
    t = TrustStateMachine()
    t.verify_payment("t1")
    t.record_violation("t1")
    assert [(e.old_level.value, e.new_level.value) for e in t.audit_log] == [
        ("new", "standard"),
        ("standard", "new"),
    ]


# --- 1.49 new 租戶限制審查 ---


MINIMAL_PLAN = {"code": "minimal", "price_cents": 0, "min_trust_level": "new"}
BIG_PLAN = {"code": "pro", "price_cents": 9900, "min_trust_level": "standard"}


def test_new_tenant_minimal_plan_without_ports_allowed():
    t = TrustStateMachine()
    d = t.review_new_tenant_request("t1", plan=MINIMAL_PLAN, minimal_plan_code="minimal")
    assert d.allowed
    assert d.violations == []


def test_new_tenant_rejected_for_non_minimal_plan():
    t = TrustStateMachine()
    d = t.review_new_tenant_request("t1", plan=BIG_PLAN, minimal_plan_code="minimal")
    assert not d.allowed
    assert any("最小方案" in v for v in d.violations)


def test_new_tenant_rejected_for_tcp_udp_ports():
    t = TrustStateMachine()
    d = t.review_new_tenant_request("t1", plan=MINIMAL_PLAN, ports=[80, 443])
    assert not d.allowed
    assert any("TCP/UDP" in v for v in d.violations)


def test_new_tenant_rejected_for_dedicated_node():
    t = TrustStateMachine()
    d = t.review_new_tenant_request("t1", plan=MINIMAL_PLAN, dedicated_node=True)
    assert not d.allowed
    assert any("專屬節點" in v for v in d.violations)


def test_standard_tenant_not_restricted():
    t = TrustStateMachine()
    t.verify_payment("t1")
    d = t.review_new_tenant_request("t1", plan=BIG_PLAN, ports=[443], dedicated_node=True)
    assert d.allowed  # 非 new 租戶不受 new 限制


# --- 1.49 檢舉自動處理 ---


def test_abuse_report_downgrades_trust_level():
    t = TrustStateMachine()
    t.verify_payment("t1")
    t.advance_days_clean("t1", 30)
    t.approve_review("t1")  # trusted
    w = AbuseWorker(trust=t)
    r = w.process_abuse_report({"target_tenant_id": "t1", "reason": "对外掃描"})
    assert r["downgraded"] is True
    assert r["trust_level"] == "standard"


def test_abuse_report_without_target_needs_triage():
    w = AbuseWorker()
    r = w.process_abuse_report({"target_tenant_id": None, "reason": "不明"})
    assert r["report_status"] == "needs_triage"
