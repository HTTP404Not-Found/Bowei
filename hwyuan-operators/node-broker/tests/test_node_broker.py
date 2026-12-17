"""node-broker 單元測試（DoD 1.26、1.27、1.28）。

全部使用記憶體 mock，不連 AWS、無真實網路呼叫。
"""

from __future__ import annotations

import pytest

from node_broker import (
    ApprovalStore,
    BoundaryRequiredError,
    EipNotApprovedError,
    IamPolicy,
    LaunchTemplateNotAllowedError,
    NodeBroker,
    NodeRequest,
    RegistrationRegistry,
    RoleNotAllowedError,
    TokenExpiredError,
    TOKEN_TTL_SECONDS,
    TokenService,
    UserDataTokenLeakError,
    WrongOperatorRoleError,
)
from node_broker.ec2 import MockEC2Client
from node_broker.eip import EipAllocator
from node_broker.iam import MockIAMClient, tenant_role_name
from node_broker.policy import TENANT_BOUNDARY_ARN, tenant_role_arn
from node_broker.ssm import MockSSMClient, SsmSendDenied


# ----------------------------------------------------------------------
# fixture
# ----------------------------------------------------------------------


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def time(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture()
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture()
def broker() -> NodeBroker:
    return NodeBroker()


def _ready_node(broker: NodeBroker, tenant: str = "alice") -> object:
    """建立一個已完成建立、running、token 交付、Node 出現的節點。"""
    node = broker.create_node(NodeRequest(tenant=tenant, plan="dedicated-small", os="linux"))
    broker.mark_running(node)
    broker.deliver_token(node)
    broker.on_node_appear(node)
    return node


# ----------------------------------------------------------------------
# 1.26 建立節點
# ----------------------------------------------------------------------


def test_create_node_success(broker: NodeBroker) -> None:
    node = broker.create_node(NodeRequest(tenant="alice", plan="dedicated-small", os="linux"))
    assert node.instance_id.startswith("i-")
    assert node.state == "launching"
    # tenant-<租戶> 角色存在且帶 boundary
    role = broker.iam.get_role(tenant_role_name("alice"))
    assert role.boundary_arn == TENANT_BOUNDARY_ARN
    assert role.arn == tenant_role_arn(broker.policy.account_id, "alice")
    # 安全群組已建
    assert node.security_group_id in broker.ec2.security_groups
    # RunInstances 用租戶 Launch Template
    assert broker.ec2.instances[node.instance_id].launch_template_id == node.launch_template_id


def test_operator_role_required() -> None:
    with pytest.raises(WrongOperatorRoleError):
        NodeBroker(operator_role="irsa-something-else")


def test_create_role_without_boundary_fails(broker: NodeBroker) -> None:
    with pytest.raises(BoundaryRequiredError):
        broker.iam.create_role("alice", boundary_arn=None)


def test_create_role_with_wrong_boundary_fails(broker: NodeBroker) -> None:
    with pytest.raises(BoundaryRequiredError):
        broker.iam.create_role(
            "alice", boundary_arn="arn:aws:iam::000000000000:policy/other-boundary"
        )


def test_pass_other_role_fails(broker: NodeBroker) -> None:
    # 嘗試傳遞非 /tenant-nodes/* 的角色（例如 rke2-server）→ 拒絕
    with pytest.raises(RoleNotAllowedError):
        broker.policy.assert_can_pass_role(
            "arn:aws:iam::000000000000:role/rke2-server", "ec2"
        )
    # 只能傳給 EC2
    with pytest.raises(RoleNotAllowedError):
        broker.policy.assert_can_pass_role(
            tenant_role_arn(broker.policy.account_id, "alice"), "lambda"
        )
    # 實際 RunInstances 傳入其他角色也失敗
    lt = broker.ec2.register_launch_template("alice", "linux")
    with pytest.raises(RoleNotAllowedError):
        broker.ec2.run_instances(
            tenant="alice",
            launch_template_id=lt.launch_template_id,
            instance_role_arn="arn:aws:iam::000000000000:role/rke2-shared",
            user_data="#!/bin/bash\necho hi\n",
            tags={},
        )


def test_run_instances_requires_tenant_launch_template(broker: NodeBroker) -> None:
    # 租戶 B 不能使用租戶 A 的 Launch Template
    lt_alice = broker.ec2.register_launch_template("alice", "linux")
    role = broker.iam.create_role("bob", boundary_arn=TENANT_BOUNDARY_ARN)
    with pytest.raises(LaunchTemplateNotAllowedError):
        broker.ec2.run_instances(
            tenant="bob",
            launch_template_id=lt_alice.launch_template_id,
            instance_role_arn=role.arn,
            user_data="#!/bin/bash\necho hi\n",
            tags={},
        )
    # 也不存在的 template
    with pytest.raises(LaunchTemplateNotAllowedError):
        broker.ec2.run_instances(
            tenant="bob",
            launch_template_id="lt-9999",
            instance_role_arn=role.arn,
            user_data="#!/bin/bash\necho hi\n",
            tags={},
        )


def test_os_is_parameter(broker: NodeBroker) -> None:
    linux = broker.create_node(NodeRequest(tenant="alice", plan="p", os="linux"))
    windows = broker.create_node(NodeRequest(tenant="bob", plan="p", os="windows"))
    assert broker.ec2.instances[linux.instance_id].os == "linux"
    assert broker.ec2.instances[windows.instance_id].os == "windows"
    # 不支援的 OS 被拒
    with pytest.raises(Exception):
        broker.create_node(NodeRequest(tenant="carol", plan="p", os="plan9"))


def test_user_data_contains_no_token(broker: NodeBroker) -> None:
    node = broker.create_node(NodeRequest(tenant="alice", plan="p", os="linux"))
    user_data = broker.ec2.instances[node.instance_id].user_data
    assert "token" not in user_data.lower()
    # 嘗試把 token 塞進 user-data 會被拒
    lt = broker.ec2.register_launch_template("alice", "linux")
    role = broker.iam.get_role(tenant_role_name("alice"))
    with pytest.raises(UserDataTokenLeakError):
        broker.ec2.run_instances(
            tenant="alice",
            launch_template_id=lt.launch_template_id,
            instance_role_arn=role.arn,
            user_data="#!/bin/bash\nTOKEN=kubernetes-the-safe-word.123\n",
            tags={},
        )


def test_registration_before_launch(broker: NodeBroker) -> None:
    """DoD 1.27a：啟動前（節點出現前）登錄預期的實例 ID 與租戶。"""
    node = broker.create_node(NodeRequest(tenant="alice", plan="p", os="linux"))
    reg = broker.registry.lookup(node.instance_id)
    assert reg is not None
    assert reg.tenant == "alice"
    # 登錄表可被 node-attestor 读取
    assert broker.registry.tenant_of(node.instance_id) == "alice"


# ----------------------------------------------------------------------
# 1.27 token 交付與健康
# ----------------------------------------------------------------------


def test_token_ttl_15m(broker: NodeBroker, clock: FakeClock) -> None:
    broker.tokens = TokenService(ssm=broker.ssm, clock=clock)
    node = broker.create_node(NodeRequest(tenant="alice", plan="p", os="linux"))
    broker.mark_running(node)
    broker.deliver_token(node)
    assert broker.tokens.create_commands[-1] == "rke2 token create --ttl 15m"
    tok = broker.tokens.tokens[node.token_id]
    assert tok.ttl_seconds == TOKEN_TTL_SECONDS == 900


def test_token_ttl_over_15m_rejected(broker: NodeBroker) -> None:
    with pytest.raises(ValueError):
        broker.tokens.create(ttl_seconds=3600)


def test_token_delivery_requires_running(broker: NodeBroker) -> None:
    node = broker.create_node(NodeRequest(tenant="alice", plan="p", os="linux"))
    with pytest.raises(Exception):
        broker.deliver_token(node)  # launching 状态，尚未 running


def test_token_delivered_via_ssm(broker: NodeBroker) -> None:
    node = _ready_node(broker)
    cmds = broker.ssm.commands_for(node.instance_id)
    assert len(cmds) == 1
    assert cmds[0].document == "AWS-RunShellScript"
    assert any("token-file" in c for c in cmds[0].parameters["commands"])


def test_ssm_send_command_requires_tenant_tag(broker: NodeBroker) -> None:
    with pytest.raises(SsmSendDenied):
        broker.ssm.send_command(
            instance_ids=("i-0000",),
            instance_tags={"i-0000": ({"Key": "Name", "Value": "x"},)},
        )


def test_token_deleted_when_node_appears(broker: NodeBroker) -> None:
    node = broker.create_node(NodeRequest(tenant="alice", plan="p", os="linux"))
    broker.mark_running(node)
    broker.deliver_token(node)
    assert not broker.tokens.tokens[node.token_id].revoked
    broker.on_node_appear(node)
    assert broker.tokens.tokens[node.token_id].revoked  # Node 出現後立即刪除
    assert node.state == "ready"


def test_expired_token_not_delivered(broker: NodeBroker, clock: FakeClock) -> None:
    broker.tokens = TokenService(ssm=broker.ssm, clock=clock)
    node = broker.create_node(NodeRequest(tenant="alice", plan="p", os="linux"))
    broker.mark_running(node)
    tok = broker.tokens.create()
    clock.advance(TOKEN_TTL_SECONDS)  # 超過 15 分鐘
    with pytest.raises(TokenExpiredError):
        broker.tokens.deliver(
            tok,
            node.instance_id,
            instance_tags={node.instance_id: [{"Key": "tenant", "Value": "alice"}]},
        )


def test_node_appear_unregistered_rejected(broker: NodeBroker) -> None:
    node = broker.create_node(NodeRequest(tenant="alice", plan="p", os="linux"))
    broker.registry.unregister(node.instance_id)  # 不在登錄表
    with pytest.raises(Exception):
        broker.on_node_appear(node)


def test_health_failure_replaces_node(broker: NodeBroker) -> None:
    old = _ready_node(broker)
    new = broker.replace_if_unhealthy(old, healthy=False)
    assert new is not None
    assert new.instance_id != old.instance_id
    # 舊實例已終止、token 已撤銷、登錄已移除
    assert broker.ec2.instances[old.instance_id].state == "terminated"
    assert broker.tokens.tokens[old.token_id].revoked
    assert broker.registry.lookup(old.instance_id) is None
    # 新實例已 running 且交付新 token
    assert new.state == "token-delivered"
    assert new.token_id != old.token_id
    # 健康時不替換
    healthy_node = _ready_node(broker, tenant="bob")
    assert broker.replace_if_unhealthy(healthy_node, healthy=True) is None


# ----------------------------------------------------------------------
# 1.28 回收與 EIP 例外
# ----------------------------------------------------------------------


def test_retire_drain_terminate_cleanup(broker: NodeBroker) -> None:
    node = _ready_node(broker)
    broker.retire(node, reason="unsubscribe")
    # drain → terminate → 刪登錄 → 刪 SG → 刪 IAM 角色
    order = [e.split(":")[0] for e in broker.events if e.startswith(("drain", "terminate", "unregister", "delete-sg", "delete-role"))]
    assert order == ["drain", "terminate", "unregister", "delete-sg", "delete-role"]
    assert broker.ec2.instances[node.instance_id].state == "terminated"
    assert broker.registry.lookup(node.instance_id) is None
    assert node.security_group_id not in broker.ec2.security_groups
    assert tenant_role_name("alice") not in {r.name for r in broker.iam.list_roles()}
    assert node.state == "terminated"


def test_retire_keeps_role_when_other_nodes_exist(broker: NodeBroker) -> None:
    n1 = _ready_node(broker, tenant="alice")
    n2 = broker.create_node(NodeRequest(tenant="alice", plan="p", os="linux"))
    broker.retire(n1)
    # 租戶還有其他節點 → 角色保留
    assert tenant_role_name("alice") in {r.name for r in broker.iam.list_roles()}
    assert n2.state == "launching"  # Node 狀態；EC2 實例預設 pending
    assert broker.ec2.instances[n2.instance_id].state == "pending"


def test_eip_without_approval_rejected(broker: NodeBroker) -> None:
    node = _ready_node(broker)
    with pytest.raises(EipNotApprovedError):
        broker.request_eip(node, app="myapp", user="alice")


def test_eip_with_approval_allocates_and_dns(broker: NodeBroker) -> None:
    node = _ready_node(broker)
    broker.approvals.approve("alice", "myapp", ports=(80, 443, 8000), approved_by="operator")
    alloc_id = broker.request_eip(node, app="myapp", user="alice")
    alloc = broker.eip.allocations[0]
    assert alloc.allocation_id == alloc_id
    assert alloc.dns_name == "myapp-alice.node.hwyuan.uk"
    assert broker.eip.dns_records == ["myapp-alice.node.hwyuan.uk"]  # external-dns 記錄
    assert broker.ec2.instances[node.instance_id].eip == alloc_id
    assert broker.ec2.instances[node.instance_id].subnet == "public-dedicated"
    assert node.eip_allocation_id == alloc_id