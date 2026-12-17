"""2.26 每租戶成本保護測試：cost_guard 三類檢查 + 通知 + 恢復。"""
from __future__ import annotations

import pytest

from app.services.cost_guard import (
    CostGuardConfig,
    CostGuardService,
    GuardAction,
)


@pytest.fixture()
def svc():
    return CostGuardService()


def test_config_defaults():
    cfg = CostGuardConfig()
    assert cfg.monthly_egress_limit_gb == 100.0
    assert cfg.max_open_ports == 20
    assert cfg.monthly_cost_threshold == 500.0


def test_egress_within_limit_allows(svc):
    d = svc.check_egress("t1", used_gb=50)
    assert d.action is GuardAction.ALLOW
    assert d.reasons == []


def test_egress_over_limit_pauses(svc):
    d = svc.check_egress("t1", used_gb=101)
    assert d.action is GuardAction.PAUSE
    assert any("出網流量" in r for r in d.reasons)
    assert svc.record_for("t1").paused is True


def test_egress_at_limit_boundary_allows(svc):
    # 恰等於上限不算超過
    assert svc.check_egress("t1", used_gb=100.0).action is GuardAction.ALLOW


def test_ports_over_limit_pauses(svc):
    d = svc.check_ports("t2", open_ports=21)
    assert d.action is GuardAction.PAUSE
    assert any("連接埠" in r for r in d.reasons)


def test_ports_within_limit_allows(svc):
    assert svc.check_ports("t2", open_ports=20).action is GuardAction.ALLOW


def test_monthly_cost_over_threshold_pauses_and_notifies():
    sent: list[tuple[str, str]] = []
    svc = CostGuardService(notify=lambda tid, msg: sent.append((tid, msg)))
    d = svc.check_monthly_cost("t3", month_cost=600)
    assert d.action is GuardAction.PAUSE
    assert any("單月費用" in r for r in d.reasons)
    assert d.notifications  # 決策內含通知
    assert sent and sent[0][0] == "t3"  # callback 被呼叫
    assert "單月費用" in svc.record_for("t3").notifications[0]


def test_monthly_cost_under_threshold_allows():
    svc = CostGuardService()
    d = svc.check_monthly_cost("t3", month_cost=499.9)
    assert d.action is GuardAction.ALLOW


def test_paused_tenant_subsequent_checks_stay_paused_without_new_reasons(svc):
    svc.check_monthly_cost("t4", month_cost=1000)
    d = svc.check_egress("t4", used_gb=9999)
    # 已暂停：不再重复产生新原因，但状态保持 paused
    assert d.action is GuardAction.ALLOW
    assert svc.record_for("t4").paused is True
    assert len(svc.record_for("t4").pause_reasons) == 1


def test_disabled_config_never_pauses():
    svc = CostGuardService(config=CostGuardConfig(enabled=False))
    assert svc.check_egress("t5", used_gb=99999).action is GuardAction.ALLOW
    assert svc.check_ports("t5", open_ports=999).action is GuardAction.ALLOW
    assert svc.record_for("t5").paused is False


def test_resume_clears_pause(svc):
    svc.check_ports("t6", open_ports=50)
    assert svc.record_for("t6").paused is True
    rec = svc.resume("t6")
    assert rec.paused is False
    assert rec.pause_reasons == []
    assert svc.check_ports("t6", open_ports=5).action is GuardAction.ALLOW


def test_per_tenant_state_isolated(svc):
    svc.check_egress("t7", used_gb=200)
    assert svc.record_for("t7").paused is True
    assert svc.record_for("t8").paused is False
    assert svc.check_egress("t8", used_gb=10).action is GuardAction.ALLOW
