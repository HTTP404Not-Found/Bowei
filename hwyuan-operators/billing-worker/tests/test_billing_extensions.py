"""任務 1.45／1.46 新增模块測試：OpenCost client、持久化、停機鉤子。

全部離線：OpenCost 用 fake fetch，集群用 MockClusterClient，不連真實系統。
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from decimal import Decimal

import pytest

from billing_worker import (
    BillingState,
    BillingWorker,
    MockOpenCostClient,
    TenantBilling,
)
from billing_worker.opencost_client import (
    HttpOpenCostClient,
    OpenCostError,
    sum_namespace_cost,
)
from billing_worker.persistence import (
    SqliteBillingStore,
    load_worker_from_store,
    sync_worker_to_store,
)
from billing_worker.suspension import (
    MockClusterClient,
    SuspensionExecutor,
    attach_suspension,
)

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


# --- HttpOpenCostClient（1.45 真 client stub）---

ALLOCATION_BODY = json.dumps({"data": [
    {"properties": {"namespace": "tenant-alice"}, "costs": {"totalCost": "0.0700"}},
    {"properties": {"namespace": "tenant-bob"}, "costs": {"totalCost": "1.2300"}},
]})


def fake_fetch(body=ALLOCATION_BODY, status=200):
    def _fetch(url):
        return status, body
    return _fetch


def test_http_client_parses_namespace_cost():
    c = HttpOpenCostClient("http://opencost:9003", fetch=fake_fetch())
    assert c.namespace_cost("tenant-alice", "2026-12-16T00:00:00Z") == D("0.0700")
    assert c.namespace_cost("tenant-bob", "2026-12-16T00:00:00Z") == D("1.23")


def test_http_client_builds_url_with_aggregate_and_window():
    c = HttpOpenCostClient("http://opencost:9003", cluster_id="hwyuan-main",
                           fetch=fake_fetch())
    c.namespace_cost("tenant-alice", "2026-12-16T00")
    url = c.calls[0]
    assert url.startswith("http://opencost:9003/allocation/compute?")
    assert "aggregate=namespace" in url
    assert "window=2026-12-16T00" in url
    assert "cluster=hwyuan-main" in url


def test_http_client_missing_namespace_returns_zero():
    c = HttpOpenCostClient("http://x", fetch=fake_fetch())
    assert c.namespace_cost("tenant-ghost", "2026-12-16T00") == D("0")


def test_http_client_raises_on_non_200():
    c = HttpOpenCostClient("http://x", fetch=fake_fetch(status=500, body="boom"))
    with pytest.raises(OpenCostError):
        c.namespace_cost("tenant-alice", "h")


def test_http_client_raises_on_bad_json():
    c = HttpOpenCostClient("http://x", fetch=fake_fetch(body="not-json"))
    with pytest.raises(OpenCostError):
        c.namespace_cost("tenant-alice", "h")


def test_http_client_sums_multiple_rows():
    body = json.dumps({"data": [
        {"properties": {"namespace": ["tenant-alice"]}, "costs": {"totalCost": "0.05"}},
        {"properties": {"namespace": "tenant-alice"}, "costs": {"totalCost": "0.02"}},
    ]})
    c = HttpOpenCostClient("http://x", fetch=fake_fetch(body=body))
    assert c.namespace_cost("tenant-alice", "h") == D("0.07")


def test_http_client_works_as_reconcile_client():
    """HttpOpenCostClient 直接當 reconcile 的 OpenCostClient 用（補差額）。"""
    from billing_worker import reconcile_hour

    c = HttpOpenCostClient("http://x", fetch=fake_fetch())
    result = reconcile_hour(c, "tenant-alice", "2026-12-16T00", D("0.05"), D("10"))
    # actual 0.07 - est 0.05 = +0.02 補扣
    assert result.adjustment == D("0.02")
    assert result.balance_after == D("9.98")


def test_worker_with_http_opencost_end_to_end():
    """BillingWorker 接 HttpOpenCostClient 跑完整 reconcile_tick。"""
    c = HttpOpenCostClient("http://x", fetch=fake_fetch())
    w = make_worker(opencost=c)
    entries = w.reconcile_tick("2026-12-16T00", T0)
    # est = (1*0.05 + 2*0.01) * 2 replicas = 0.14；actual 0.07 → 退費 0.07
    assert entries[0].amount == D("-0.07")
    assert w.tenants["alice"].balance == D("100") + D("0.07")


def test_sum_namespace_cost_list_shape():
    payload = {"data": [{"properties": {"namespace": ["a", "b"]},
                         "costs": {"totalCost": "1"}}]}
    assert sum_namespace_cost(payload, "b") == D("1")


# --- 持久化（1.45）---

def test_sqlite_store_roundtrip_balances_and_ledger():
    store = SqliteBillingStore(":memory:")
    w = make_worker()
    w.estimate_tick(T0)
    w.topup("alice", D("50"), T0 + timedelta(minutes=5))
    sync_worker_to_store(w, store)

    w2 = load_worker_from_store(store)
    assert w2.tenants["alice"].balance == w.tenants["alice"].balance
    assert len(w2.ledger) == len(w.ledger)
    assert w2.ledger[-1].kind == "topup"
    # Decimal 精确性：余额字串往返不失真
    expected = D("150") - D("0.14") * D(5) / D(60)  # 100 - 5min est + 50
    assert w2.tenants["alice"].balance == expected
    assert str(w2.tenants["alice"].balance) == str(w.tenants["alice"].balance)


def test_sqlite_store_roundtrip_state_machine():
    store = SqliteBillingStore(":memory:")
    w = make_worker(balance="0.01")
    w.estimate_tick(T0)  # 扣款后余额转负 → LOW_BALANCE
    assert w.machines["alice"].state is BillingState.LOW_BALANCE
    sync_worker_to_store(w, store)
    w2 = load_worker_from_store(store)
    assert w2.machines["alice"].state == w.machines["alice"].state


def test_load_worker_rebinds_suspend_hooks():
    """重啟後停機鉤子仍有效（on_scale_down 重新注册路径）。"""
    store = SqliteBillingStore(":memory:")
    w = make_worker()
    sync_worker_to_store(w, store)

    client = MockClusterClient()
    client.deployments["tenant-alice"] = ["app"]
    client.replicas[("tenant-alice", "app")] = 3
    w2 = load_worker_from_store(store)
    executor = SuspensionExecutor(client)
    executor.register_routes("tenant-alice", ["alice.app.hwyuan.uk"])
    attach_suspension(w2, executor)

    # 直接推到 GRACE_PERIOD 再抽干余额，宽限期过后应 SUSPENDED
    tb = w2.tenants["alice"]
    tb.balance = D("-1")
    machine = w2.machines["alice"]
    machine.state = BillingState.GRACE_PERIOD
    machine.grace_started_at = T0
    later = T0 + timedelta(hours=100)
    w2.estimate_tick(later)
    assert w2.machines["alice"].state is BillingState.SUSPENDED
    assert client.replicas[("tenant-alice", "app")] == 0
    assert ("tenant-alice", "alice.app.hwyuan.uk") not in client.routes


def test_file_backed_store_persists_across_instances(tmp_path):
    path = str(tmp_path / "billing.sqlite")
    w = make_worker()
    w.estimate_tick(T0)
    sync_worker_to_store(w, SqliteBillingStore(path))
    w2 = load_worker_from_store(SqliteBillingStore(path))
    assert w2.tenants["alice"].balance == w.tenants["alice"].balance


# --- 停機鉤子（1.46）---

def _setup_cluster():
    client = MockClusterClient()
    client.deployments["tenant-alice"] = ["web", "api"]
    client.replicas[("tenant-alice", "web")] = 3
    client.replicas[("tenant-alice", "api")] = 2
    client.routes.add(("tenant-alice", "alice.app.hwyuan.uk"))
    executor = SuspensionExecutor(client)
    executor.register_routes("tenant-alice", ["alice.app.hwyuan.uk"])
    return client, executor


def test_suspend_scales_to_zero_and_deletes_routes():
    client, executor = _setup_cluster()
    executor.suspend("tenant-alice")
    assert client.replicas[("tenant-alice", "web")] == 0
    assert client.replicas[("tenant-alice", "api")] == 0
    assert ("tenant-alice", "alice.app.hwyuan.uk") not in client.routes
    assert ("scale", "tenant-alice", "web", 0) in client.calls
    assert ("delete_route", "tenant-alice", "alice.app.hwyuan.uk") in client.calls
    assert executor.suspended == {"tenant-alice"}


def test_suspend_is_idempotent():
    client, executor = _setup_cluster()
    executor.suspend("tenant-alice")
    n = len(client.calls)
    executor.suspend("tenant-alice")
    assert len(client.calls) == n  # 不重复快照／撤路由


def test_resume_restores_snapshot():
    client, executor = _setup_cluster()
    executor.suspend("tenant-alice")
    executor.resume("tenant-alice")
    assert client.replicas[("tenant-alice", "web")] == 3
    assert client.replicas[("tenant-alice", "api")] == 2
    assert ("tenant-alice", "alice.app.hwyuan.uk") in client.routes
    assert ("create_route", "tenant-alice", "alice.app.hwyuan.uk") in client.calls


def test_resume_without_suspend_is_noop():
    client, executor = _setup_cluster()
    executor.resume("tenant-alice")
    assert client.calls == []


def test_attach_suspension_wires_state_machine(tmp_path=None):
    """完整流程：余额转负→宽限到期→SUSPENDED→缩0撤路由→储值→恢复。"""
    client, executor = _setup_cluster()
    w = make_worker(balance="0.01")
    attach_suspension(w, executor)

    w.estimate_tick(T0)  # 扣款后余额转负 → LOW_BALANCE
    assert w.tenants["alice"].balance < 0
    w.estimate_tick(T0 + timedelta(hours=1))  # → GRACE_PERIOD（起算）
    assert w.machines["alice"].state is BillingState.GRACE_PERIOD
    later = T0 + timedelta(hours=1) + timedelta(hours=100)  # 宽限期 72h 过后
    w.estimate_tick(later)  # → SUSPENDED，触发 hook
    assert w.machines["alice"].state is BillingState.SUSPENDED
    assert client.replicas[("tenant-alice", "web")] == 0
    assert ("tenant-alice", "alice.app.hwyuan.uk") not in client.routes

    w.topup("alice", D("20"), later)  # 储值恢复
    assert w.machines["alice"].state is BillingState.ACTIVE
    assert client.replicas[("tenant-alice", "web")] == 3
    assert ("tenant-alice", "alice.app.hwyuan.uk") in client.routes
