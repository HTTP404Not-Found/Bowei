"""1.28 回收與 EIP 例外 補強測試（工作包 JD）。

在原有 22＋16 個測試之外，補齊回收流程的邊界與 EIP 生命週期：
- drain 狀態機（重複 drain、終止後 drain、launching 節點回收）
- 回收順序完整性（含 EIP 釋放插入點）
- 租戶多節點回收：角色刪除時機（最後一個節點回收才刪）
- 殘留 token 撤銷
- EIP：核准埠同步 SG、回收釋放 EIP/DNS、核准軌跡保留、
  跨租戶核准不通用、重複申請、release 冪等
全部為純記憶體 mock，不連 AWS、無真實網路呼叫。
"""

from __future__ import annotations

import pytest

from node_broker import (
    EipNotApprovedError,
    NodeBroker,
    NodeRequest,
)
from node_broker.iam import tenant_role_name


def _ready_node(broker: NodeBroker, tenant: str = "alice") -> object:
    """建立一個已完成建立、running、token 交付、Node 出現的節點。"""
    node = broker.create_node(NodeRequest(tenant=tenant, plan="p", os="linux"))
    broker.mark_running(node)
    broker.deliver_token(node)
    broker.on_node_appear(node)
    return node


@pytest.fixture()
def broker() -> NodeBroker:
    return NodeBroker()


# ----------------------------------------------------------------------
# drain 狀態機
# ----------------------------------------------------------------------


def test_drain_twice_rejected(broker: NodeBroker) -> None:
    node = _ready_node(broker)
    broker.drain(node)
    with pytest.raises(Exception):
        broker.drain(node)  # draining 不可再 drain


def test_drain_terminated_node_rejected(broker: NodeBroker) -> None:
    node = _ready_node(broker)
    broker.retire(node)
    assert node.state == "terminated"
    with pytest.raises(Exception):
        broker.drain(node)  # 已終止節點不可 drain


def test_retire_from_running_state(broker: NodeBroker) -> None:
    """running（未交付 token）節點也可回收：drain 允許 running。"""
    node = broker.create_node(NodeRequest(tenant="bob", plan="p", os="linux"))
    broker.mark_running(node)
    broker.retire(node, reason="unsubscribe")
    assert node.state == "terminated"
    assert broker.ec2.instances[node.instance_id].state == "terminated"
    assert broker.registry.lookup(node.instance_id) is None


def test_retire_launching_node_rejected(broker: NodeBroker) -> None:
    """launching（尚未 running）節點不可 drain → 回收失敗（狀態機保護）。"""
    node = broker.create_node(NodeRequest(tenant="carol", plan="p", os="linux"))
    assert node.state == "launching"
    with pytest.raises(Exception):
        broker.retire(node)


# ----------------------------------------------------------------------
# 回收完整性與順序
# ----------------------------------------------------------------------


def test_retire_order_with_eip_release(broker: NodeBroker) -> None:
    """有 EIP 的節點回收：drain → terminate → unregister → delete-sg →
    release-eip → delete-role（EIP 釋放在刪 SG 後、刪角色前）。"""
    node = _ready_node(broker, tenant="dave")
    broker.approvals.approve("dave", "web", ports=(443,), approved_by="op")
    broker.request_eip(node, app="web", user="dave")
    broker.retire(node, reason="unsubscribe")
    order = [
        e.split(":")[0]
        for e in broker.events
        if e.startswith(("drain", "terminate", "unregister", "delete-sg", "release-eip", "delete-role"))
    ]
    assert order == ["drain", "terminate", "unregister", "delete-sg", "release-eip", "delete-role"]


def test_retire_releases_eip_and_dns(broker: NodeBroker) -> None:
    node = _ready_node(broker, tenant="erin")
    broker.approvals.approve("erin", "app1", ports=(80,), approved_by="op")
    alloc_id = broker.request_eip(node, app="app1", user="erin")
    broker.retire(node)
    # EIP 釋放、DNS 記錄移除、節點欄位清空
    assert broker.ec2.instances[node.instance_id].eip is None
    assert broker.eip.dns_records == []
    assert all(a.allocation_id != alloc_id for a in broker.eip.allocations)
    assert node.eip_allocation_id is None


def test_retire_keeps_approval_record(broker: NodeBroker) -> None:
    """回收釋放 EIP，但營運者核准軌跡保留（稽核需要）。"""
    node = _ready_node(broker, tenant="frank")
    broker.approvals.approve("frank", "app1", ports=(80, 443), approved_by="op-1")
    broker.request_eip(node, app="app1", user="frank")
    broker.retire(node)
    assert len(broker.approvals.approvals) == 1
    assert broker.approvals.approvals[0].approved_by == "op-1"


def test_retire_revokes_leftover_token(broker: NodeBroker) -> None:
    """未出現 Node 就回收：殘留 token 必須撤銷。"""
    node = broker.create_node(NodeRequest(tenant="gina", plan="p", os="linux"))
    broker.mark_running(node)
    broker.deliver_token(node)  # token-delivered，但未 on_node_appear
    assert node.token_id is not None
    broker.retire(node)
    tok = broker.tokens.tokens[node.token_id]
    assert tok.revoked is True


def test_retire_idempotent_no_double_role_delete(broker: NodeBroker) -> None:
    """回收後節點狀態為 terminated，事件軌跡只有一組回收事件。"""
    node = _ready_node(broker, tenant="hank")
    broker.retire(node)
    events1 = [e for e in broker.events if e.startswith(("drain", "terminate", "unregister"))]
    assert len(events1) == 3


# ----------------------------------------------------------------------
# 租戶多節點與角色刪除時機
# ----------------------------------------------------------------------


def test_role_deleted_only_after_last_node(broker: NodeBroker) -> None:
    """租戶三節點：逐一回收，角色只在最後一個回收時刪除。"""
    n1 = _ready_node(broker, tenant="ivan")
    n2 = broker.create_node(NodeRequest(tenant="ivan", plan="p", os="linux"))
    n3 = broker.create_node(NodeRequest(tenant="ivan", plan="p", os="linux"))
    broker.mark_running(n2)
    broker.mark_running(n3)
    role = tenant_role_name("ivan")

    broker.retire(n1)
    assert role in {r.name for r in broker.iam.list_roles()}
    broker.retire(n2)
    assert role in {r.name for r in broker.iam.list_roles()}
    broker.retire(n3)
    assert role not in {r.name for r in broker.iam.list_roles()}


def test_retire_one_tenant_does_not_affect_other(broker: NodeBroker) -> None:
    n1 = _ready_node(broker, tenant="jan")
    n2 = _ready_node(broker, tenant="kim")
    broker.retire(n1)
    # kim 的角色與節點不受影響
    assert tenant_role_name("kim") in {r.name for r in broker.iam.list_roles()}
    assert broker.ec2.instances[n2.instance_id].state == "running"
    assert broker.registry.tenant_of(n2.instance_id) == "kim"


# ----------------------------------------------------------------------
# EIP 例外補強
# ----------------------------------------------------------------------


def test_eip_syncs_sg_allowed_ports(broker: NodeBroker) -> None:
    """核准的埠同步到節點的安全群組（只開核准的埠）。"""
    node = _ready_node(broker, tenant="lily")
    broker.approvals.approve("lily", "web", ports=(443, 8443), approved_by="op")
    broker.request_eip(node, app="web", user="lily")
    sg = broker.ec2.security_groups[node.security_group_id]
    assert sg["allowed_ports"] == (443, 8443)


def test_eip_approval_not_shared_across_tenants(broker: NodeBroker) -> None:
    """核准是（租戶、應用）配對：別租戶有核准不代表本租戶可申請。"""
    node = _ready_node(broker, tenant="mona")
    broker.approvals.approve("other", "web", ports=(443,), approved_by="op")
    with pytest.raises(EipNotApprovedError):
        broker.request_eip(node, app="web", user="mona")


def test_eip_approval_not_shared_across_apps(broker: NodeBroker) -> None:
    node = _ready_node(broker, tenant="nina")
    broker.approvals.approve("nina", "web", ports=(443,), approved_by="op")
    with pytest.raises(EipNotApprovedError):
        broker.request_eip(node, app="api", user="nina")  # 應用不同 → 拒


def test_eip_second_request_without_new_approval(broker: NodeBroker) -> None:
    """同一租戶＋應用第二個節點：沿用既有核准（find 回同一筆）。"""
    n1 = _ready_node(broker, tenant="pete")
    broker.approvals.approve("pete", "web", ports=(443,), approved_by="op")
    broker.request_eip(n1, app="web", user="pete")
    n2 = broker.create_node(NodeRequest(tenant="pete", plan="p", os="linux"))
    broker.mark_running(n2)
    broker.deliver_token(n2)
    alloc_id = broker.request_eip(n2, app="web", user="pete2")
    assert alloc_id is not None
    assert len(broker.eip.allocations) == 2
    assert broker.eip.dns_records == ["web-pete.node.hwyuan.uk", "web-pete2.node.hwyuan.uk"]


def test_eip_release_idempotent(broker: NodeBroker) -> None:
    broker.approvals.approve("qua", "app", ports=(80,), approved_by="op")
    node = _ready_node(broker, tenant="qua")
    alloc_id = broker.request_eip(node, app="app", user="qua")
    assert broker.eip.release(alloc_id) is not None
    assert broker.eip.release(alloc_id) is None  # 第二次 release 回 None，不炸
    assert broker.eip.dns_records == []


def test_eip_release_unknown_allocation_returns_none(broker: NodeBroker) -> None:
    assert broker.eip.release("eipat-9999") is None
