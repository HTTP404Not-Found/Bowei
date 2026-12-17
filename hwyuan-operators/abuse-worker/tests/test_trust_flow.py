"""1.49 信任分級流程補齊測試：min_trust_level Fallback、累計降級、旗標重置、
namespace 信任標籤（連動 1.19a）、檢舉累計與 audit 軌跡。

與 test_abuse_worker.py 的信任測試互補：那边覆盖单步转移，
这边覆盖完整生命周期与边界条件。
"""

from __future__ import annotations

import pytest

from abuse_worker import (
    AbuseWorker,
    TrustLevel,
    TrustStateMachine,
    TrustTransitionError,
    namespace_trust_labels,
)

MINIMAL_PLAN = {"code": "minimal", "price_cents": 0, "min_trust_level": "new"}
BIG_PLAN = {"code": "pro", "price_cents": 9900, "min_trust_level": "standard"}


def _make_trusted(t: TrustStateMachine, tenant: str = "t1") -> None:
    t.verify_payment(tenant)
    t.advance_days_clean(tenant, 30)
    t.approve_review(tenant)
    assert t.level(tenant) == TrustLevel.TRUSTED


# --- review_new_tenant_request：min_trust_level fallback（无 minimal_plan_code）---


def test_review_uses_min_trust_level_fallback_when_no_minimal_code():
    t = TrustStateMachine()
    d = t.review_new_tenant_request("t1", plan=MINIMAL_PLAN)  # 未提供 minimal_plan_code
    assert d.allowed
    assert d.violations == []


def test_review_fallback_rejects_plan_not_for_new():
    t = TrustStateMachine()
    d = t.review_new_tenant_request("t1", plan=BIG_PLAN)  # min_trust_level=standard
    assert not d.allowed
    assert any("min_trust_level" in v for v in d.violations)


# --- 违规累计与降级链 ---


def test_violation_resets_payment_and_clean_flags():
    t = TrustStateMachine()
    _make_trusted(t)
    st = t.state("t1")
    assert st.payment_verified and st.admin_reviewed and st.days_clean >= 30
    t.record_violation("t1")
    assert st.payment_verified is False
    assert st.admin_reviewed is False
    assert st.days_clean == 0


def test_cumulative_violations_walk_trusted_down_to_new():
    """trusted 连续违规：第 1 次→standard、第 2 次→new、第 3 次达门槛（new→new）。"""
    t = TrustStateMachine()
    _make_trusted(t)
    assert t.record_violation("t1") == TrustLevel.STANDARD
    assert t.record_violation("t1") == TrustLevel.NEW
    assert t.record_violation("t1") == TrustLevel.NEW
    assert t.state("t1").violations == 3
    transitions = [(e.old_level.value, e.new_level.value) for e in t.audit_log]
    assert transitions == [
        ("new", "standard"),   # verify_payment
        ("standard", "trusted"),  # approve_review
        ("trusted", "standard"),
        ("standard", "new"),
        ("new", "new"),  # 门槛触发（同级记录仍留 audit 轨迹）
    ]


def test_violation_on_new_tenant_only_counts():
    t = TrustStateMachine()
    before = len(t.audit_log)
    level = t.record_violation("t1")  # new → new，仅累计
    assert level == TrustLevel.NEW
    assert t.state("t1").violations == 1
    assert len(t.audit_log) == before  # 无转移则不写 audit


def test_approve_review_on_new_raises():
    t = TrustStateMachine()
    t.advance_days_clean("t1", 30)
    with pytest.raises(TrustTransitionError):
        t.approve_review("t1")  # 未付款验证、仍为 new


def test_reverify_after_violation_does_not_reupgrade_level():
    """违规后重新付款验证：standard 级不再转移（仅 new→standard 会升）。"""
    t = TrustStateMachine()
    _make_trusted(t)
    t.record_violation("t1")  # trusted → standard，旗旗重置
    assert t.verify_payment("t1") == TrustLevel.STANDARD  # 不回升到 trusted
    assert t.state("t1").payment_verified is True


# --- namespace 信任标签（连动 1.19a）---


def test_namespace_trust_labels_for_each_level():
    assert namespace_trust_labels(TrustLevel.NEW) == {"hwyuan.trust-level": "new"}
    assert namespace_trust_labels(TrustLevel.STANDARD) == {"hwyuan.trust-level": "standard"}
    assert namespace_trust_labels(TrustLevel.TRUSTED) == {"hwyuan.trust-level": "trusted"}


# --- 檢舉完整生命周期 ---


def test_repeated_reports_walk_trust_down_with_audit_trail():
    t = TrustStateMachine()
    _make_trusted(t)
    w = AbuseWorker(trust=t)
    r1 = w.process_abuse_report({"target_tenant_id": "t1", "reason": "对外扫描"})
    assert r1["downgraded"] is True and r1["trust_level"] == "standard"
    r2 = w.process_abuse_report({"target_tenant_id": "t1", "reason": "再度违规"})
    assert r2["downgraded"] is True and r2["trust_level"] == "new"
    r3 = w.process_abuse_report({"target_tenant_id": "t1", "reason": "第三次"})
    assert r3["downgraded"] is False  # 已是 new，仅累计
    assert r3["trust_level"] == "new"
    # audit 留有完整降级轨迹（DoD：处理纪录写入 audit_logs 精神）
    transitions = [(e.old_level.value, e.new_level.value) for e in t.audit_log]
    assert ("trusted", "standard") in transitions
    assert ("standard", "new") in transitions


def test_report_on_unknown_tenant_creates_state_and_counts():
    w = AbuseWorker()
    r = w.process_abuse_report({"target_tenant_id": "t-unknown", "reason": "不明目标"})
    assert r["report_status"] == "processed"
    assert r["trust_level"] == "new"  # 新状态默认 new，无降级
    assert r["downgraded"] is False
    assert w.trust.state("t-unknown").violations == 1