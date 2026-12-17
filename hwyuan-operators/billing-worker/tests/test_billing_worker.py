"""billing-worker 單元測試（pytest，mock OpenCost，無真實網路呼叫）。"""

from datetime import datetime, timedelta
from decimal import Decimal

import pytest

from billing_worker import (
    BillingState,
    BillingStateMachine,
    BillingWorker,
    MockOpenCostClient,
    RateCard,
    TenantBilling,
    estimate_for_period,
    estimate_hourly_rate,
    reconcile_hour,
)
from billing_worker.rates import dedicated_instance_hourly

D = Decimal
T0 = datetime(2026, 12, 16, 0, 0, 0)


def make_worker(balance="100", opencost=None):
    w = BillingWorker(opencost=opencost or MockOpenCostClient())
    tb = TenantBilling(
        tenant="alice", namespace="tenant-alice", balance=D(balance),
        cpu_cores=D("1"), mem_gb=D("2"), replicas=2,
    )
    w.register_tenant(tb)
    return w


# --- 預估扣款計算 ---

def test_hourly_rate_from_requests():
    # 1 core × 0.05 + 2 GB × 0.01 = 0.07 /副本；2 副本 = 0.14 /小時
    rate = estimate_hourly_rate(D("1"), D("2"), 2)
    assert rate == D("0.14")


def test_hourly_rate_includes_gpu_and_scales_with_replicas():
    rate = estimate_hourly_rate(D("2"), D("4"), 3, gpu=D("1"))
    # (2×0.05 + 4×0.01 + 1×0.80) × 3 = (0.10+0.04+0.80)×3 = 2.82
    assert rate == D("2.82")


def test_five_minute_estimate():
    # 0.14/小時 × 5/60
    amount = estimate_for_period(D("0.14"), 5)
    assert amount == D("0.14") * D(5) / D(60)


def test_dedicated_instances_billed_per_instance_hour():
    # 3 台專屬節點 × 0.10/實例小時 × 60 分鐘 = 0.30
    amount = estimate_for_period(D("0"), 60, dedicated_instances=3)
    assert amount == D("0.30")
    assert dedicated_instance_hourly(3) == D("0.30")


def test_estimate_tick_debits_balance_and_records_ledger():
    w = make_worker(balance="10")
    entries = w.estimate_tick(T0)
    tb = w.tenants["alice"]
    # 每 5 分鐘扣 0.14 × 5/60
    assert tb.balance == D("10") - D("0.14") * D(5) / D(60)
    assert len(entries) == 1
    assert entries[0].kind == "estimate"
    assert entries[0].amount < 0


# --- OpenCost 對帳 ---

def test_reconcile_adds_charge_when_actual_exceeds_estimate():
    oc = MockOpenCostClient(costs={("tenant-alice", "2026-12-16T00"): D("1.00")})
    result = reconcile_hour(oc, "tenant-alice", "2026-12-16T00", D("0.50"), D("10"))
    assert result.adjustment == D("0.50")  # 補扣
    assert result.balance_after == D("9.50")  # 10 - 0.50
    assert oc.calls == [("tenant-alice", "2026-12-16T00")]


def test_reconcile_refunds_when_actual_below_estimate():
    oc = MockOpenCostClient(costs={("tenant-alice", "h"): D("0.20")})
    result = reconcile_hour(oc, "tenant-alice", "h", D("0.50"), D("10"))
    assert result.adjustment == D("-0.30")  # 退費
    assert result.balance_after == D("10.30")  # 10 + 0.30


def test_reconcile_tick_applies_adjustment_to_balance():
    oc = MockOpenCostClient(costs={("tenant-alice", "h0"): D("0.00")})
    w = make_worker(balance="10", opencost=oc)
    w.estimate_tick(T0)
    before = w.tenants["alice"].balance
    w.reconcile_tick("h0", T0 + timedelta(hours=1))
    # 實際成本 0 → 退回整小時預估額（adjustment = 0 - 0.14，餘額加回）
    est_hour = D("0.14")
    assert w.tenants["alice"].balance == before + est_hour
    kinds = [e.kind for e in w.ledger]
    assert kinds == ["estimate", "reconcile"]


# --- 欠費狀態機 ---

def test_state_machine_low_balance_then_grace():
    sm = BillingStateMachine(grace_hours=72)
    assert sm.check_balance(D("-1"), T0) is BillingState.LOW_BALANCE
    assert sm.check_balance(D("-1"), T0 + timedelta(hours=1)) is BillingState.GRACE_PERIOD
    assert "low_balance_notice" in sm.notifications_sent
    assert "grace_period_notice" in sm.notifications_sent


def test_state_machine_grace_expiry_suspends():
    suspended = []
    sm = BillingStateMachine(grace_hours=72, on_suspend=lambda: suspended.append(True))
    sm.check_balance(D("-1"), T0)  # LOW_BALANCE
    sm.check_balance(D("-1"), T0 + timedelta(hours=1))  # GRACE 開始
    # 寬限期內不動
    assert sm.check_balance(D("-1"), T0 + timedelta(hours=71)) is BillingState.GRACE_PERIOD
    # 超過 72 小時 → 停機（縮到 0、撤路由由 hook 執行）
    assert sm.check_balance(D("-1"), T0 + timedelta(hours=73)) is BillingState.SUSPENDED
    assert suspended == [True]
    assert sm.suspended_at == T0 + timedelta(hours=73)


def test_state_machine_topup_resumes():
    resumed = []
    sm = BillingStateMachine(
        grace_hours=72,
        on_suspend=lambda: None,
        on_resume=lambda: resumed.append(True),
    )
    sm.check_balance(D("-1"), T0)
    sm.check_balance(D("-1"), T0 + timedelta(hours=1))
    assert sm.state is BillingState.GRACE_PERIOD
    sm.check_balance(D("5"), T0 + timedelta(hours=2))  # 儲值
    assert sm.state is BillingState.ACTIVE
    assert resumed == [True]


def test_worker_suspend_hook_and_recovery():
    w = make_worker(balance="0.001")
    scaled = []
    w.on_scale_down("alice", lambda: scaled.append("scale_to_0_and_remove_routes"))
    # 第一個 5 分鐘 tick 就會扣到負數
    w.estimate_tick(T0)
    assert w.machines["alice"].state is BillingState.LOW_BALANCE
    # 儲值恢復
    w.topup("alice", D("20"), T0 + timedelta(minutes=5))
    assert w.machines["alice"].state is BillingState.ACTIVE
    assert scaled == []  # 還沒停機


def test_worker_full_suspension_flow():
    w = make_worker(balance="0")
    scaled = []
    w.on_scale_down("alice", lambda: scaled.append(True))
    # 連續 5 分鐘 tick 把餘額扣負
    now = T0
    for _ in range(3):
        w.estimate_tick(now)
        now += timedelta(minutes=5)
    assert w.tenants["alice"].balance < 0
    # tick1: ACTIVE→LOW_BALANCE；tick2: LOW_BALANCE→GRACE_PERIOD（寬限期開始）
    assert w.machines["alice"].state is BillingState.GRACE_PERIOD
    assert w.machines["alice"].grace_started_at is not None