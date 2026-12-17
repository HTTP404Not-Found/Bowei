"""tcp-gateway 單元測試（pytest）。"""

import pytest

from tcp_gateway import (
    MockNLBClient,
    PortRegistry,
    PoolFullError,
    TcpGateway,
    available_listeners,
    max_workers_for_listeners,
    plan_sync,
    tcp_hostname,
)
from tcp_gateway.capacity import NLB_MAX_LISTENERS, TOTAL_TARGET_BUDGET
from tcp_gateway.ports import NODEPORT_MAX, NODEPORT_MIN


# --- 容量計算（R6）---

def test_capacity_capped_at_50_for_few_nodes():
    # 節點數少時受 50 上限約束
    assert available_listeners(1) == 50
    assert available_listeners(10) == 50  # 500//10 = 50
    assert available_listeners(0) == NLB_MAX_LISTENERS


def test_capacity_floor_formula():
    # min(50, floor(500 / 節點數))
    assert available_listeners(11) == 45  # 500//11 = 45
    assert available_listeners(100) == 5
    assert available_listeners(500) == 1
    assert available_listeners(501) == 0


def test_capacity_inverse():
    assert max_workers_for_listeners(50) == 10
    assert max_workers_for_listeners(45) == 11
    assert max_workers_for_listeners(0) == 0


# --- 埠分配表 ---

def test_port_allocation_within_nodeport_range():
    reg = PortRegistry()
    a = reg.allocate("t1", "app1")
    assert NODEPORT_MIN <= a.port <= NODEPORT_MAX
    assert not reg.is_available(a.port)
    assert reg.count() == 1


def test_port_release_and_reuse():
    reg = PortRegistry()
    a = reg.allocate("t1", "app1")
    reg.release("t1", "app1")
    assert reg.count() == 0
    # 释放後可被重用（FIFO 释放池）
    b = reg.allocate("t2", "app2")
    assert b.port == a.port


def test_duplicate_owner_rejected():
    reg = PortRegistry()
    reg.allocate("t1", "app1")
    with pytest.raises(ValueError):
        reg.allocate("t1", "app1")


def test_preferred_port_fallback():
    reg = PortRegistry()
    reg.allocate("t1", "app1", preferred=30100)
    # 30100 被占用時向後找
    b = reg.allocate("t2", "app2", preferred=30100)
    assert b.port == 30101


# --- NLB 規劃（mock client）---

def test_plan_sync_creates_listener_and_targets():
    client = MockNLBClient()
    action = plan_sync(client, 30080, ["i-1", "i-2"], "tg-a")
    assert action["created_listeners"] == ["30080"]
    assert client.list_targets("tg-a") == ["i-1", "i-2"]
    # 同號 listener
    assert [s.port for s in client.list_listeners()] == [30080]


def test_plan_sync_scale_up_and_down():
    client = MockNLBClient()
    plan_sync(client, 30080, ["i-1"], "tg-a")
    up = plan_sync(client, 30080, ["i-1", "i-2"], "tg-a")
    assert up["registered"] == ["i-2"]
    assert up["created_listeners"] == []  # listener 已存在不重建
    down = plan_sync(client, 30080, ["i-1"], "tg-a")
    assert down["deregistered"] == ["i-2"]
    assert client.list_targets("tg-a") == ["i-1"]


# --- 端到端 gateway ---

def test_gateway_create_route_registers_all_pool_nodes():
    gw = TcpGateway()
    gw.add_pool_nodes(["i-1", "i-2", "i-3"])
    route = gw.create_route("alice", "web")
    tg = gw._tg_name(route)
    assert gw.nlb.list_targets(tg) == ["i-1", "i-2", "i-3"]
    assert route.port == NODEPORT_MIN  # 第一個分配的埠


def test_gateway_sync_after_ca_scale():
    gw = TcpGateway()
    gw.add_pool_nodes(["i-1", "i-2"])
    route = gw.create_route("alice", "web")
    tg = gw._tg_name(route)
    # CA 扩容
    gw.add_pool_nodes(["i-3"])
    gw.sync_all_workers()
    assert gw.nlb.list_targets(tg) == ["i-1", "i-2", "i-3"]
    # CA 縮容
    gw.remove_pool_nodes(["i-2"])
    gw.sync_all_workers()
    assert gw.nlb.list_targets(tg) == ["i-1", "i-3"]


def test_gateway_dedicated_route_only_registers_dedicated_nodes():
    gw = TcpGateway()
    gw.add_pool_nodes(["i-1", "i-2"])
    gw.create_route("alice", "web", dedicated=True, dedicated_nodes=("i-ded-1",))
    # 共享池路由不受專屬節點影響
    for r in gw._routes.values():
        if r.dedicated:
            assert gw.nlb.list_targets(gw._tg_name(r)) == ["i-ded-1"]


def test_gateway_pool_full_suggests_dedicated():
    gw = TcpGateway()
    gw.add_pool_nodes([f"i-{n}" for n in range(11)])  # capacity = 45
    for n in range(45):
        gw.create_route(f"t{n}", f"app{n}")
    with pytest.raises(PoolFullError, match="專屬方案"):
        gw.create_route("t46", "app46")


def test_gateway_delete_route_releases_port():
    gw = TcpGateway()
    gw.add_pool_nodes(["i-1"])
    route = gw.create_route("alice", "web")
    port = route.port
    gw.delete_route("alice", "web")
    assert gw.registry.count() == 0
    # 埠可被重新分配
    route2 = gw.create_route("bob", "api")
    assert route2.port == port


def test_dns_hostname():
    assert tcp_hostname("web", "alice") == "web-alice.tcp.hwyuan.uk"
    with pytest.raises(ValueError):
        tcp_hostname("Web", "alice")  # 大写不合法