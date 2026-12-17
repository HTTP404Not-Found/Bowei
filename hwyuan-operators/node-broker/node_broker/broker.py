"""node-broker 主邏輯：建立節點 → token 交付與健康 → 回收與 EIP 例外。

DoD 對照：
- 1.26 建立節點：以 `irsa-node-broker` 執行；建立 `tenant-<租戶>` 角色
  （必須帶 permissions boundary）、安全群組；RunInstances 只能用租戶
  Launch Template；OS 為參數；user-data 不含 token。
- 1.27 token 交付與健康：實例 running 後 `rke2 token create --ttl 15m`，
  經 SSM Run Command 寫入並啟動 agent；Node 出現後立即刪除 token；
  健康檢查失敗自動替換。
- 1.28 回收與 EIP 例外：drain → 終止 → 刪 IAM／SG／登錄；EIP 只有
  營運者核准紀錄存在時才配置，否則拒絕。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .ec2 import Instance, MockEC2Client
from .eip import ApprovalStore, EipAllocator
from .errors import (
    NodeBrokerError,
    WrongOperatorRoleError,
)
from .iam import MockIAMClient, tenant_role_name
from .policy import IamPolicy, TENANT_BOUNDARY_ARN
from .registry import RegistrationRegistry
from .ssm import MockSSMClient, SSMClientProtocol
from .token import TOKEN_TTL_SECONDS, TokenService

#: 節點生命週期狀態（architecture.md §5）。
VALID_STATES = (
    "launching",
    "running",
    "token-delivered",
    "ready",
    "draining",
    "terminated",
)

#: user-data：不含任何 token，等待 SSM 交付（DoD 1.25／1.26）。
_USER_DATA = (
    "#!/bin/bash\n"
    "set -eux\n"
    "# rke2 agent 啟動後等待 SSM Run Command 交付 bootstrap 設定\n"
    "systemctl enable --now rke2-agent\n"
)

SUPPORTED_OS = ("linux", "windows")


@dataclass
class NodeRequest:
    """建立節點請求：租戶、方案、OS（參數）、容量。"""

    tenant: str
    plan: str
    os: str = "linux"
    instance_type: str = "m7i-flex.large"
    app: str | None = None
    user: str | None = None


@dataclass
class Node:
    instance_id: str
    tenant: str
    plan: str
    os: str
    instance_type: str
    instance_role_arn: str
    launch_template_id: str
    security_group_id: str
    state: str = "launching"
    token_id: str | None = None
    eip_allocation_id: str | None = None


@dataclass
class NodeBroker:
    """node-broker 核心 orchestrator。"""

    policy: IamPolicy = field(default_factory=IamPolicy)
    iam: MockIAMClient | None = None
    ec2: MockEC2Client | None = None
    ssm: SSMClientProtocol | None = None
    tokens: TokenService | None = None
    registry: RegistrationRegistry | None = None
    approvals: ApprovalStore | None = None
    eip: EipAllocator | None = None
    operator_role: str = "irsa-node-broker"

    # 事件軌跡（供測試驗證 drain → terminate 順序與回收完整性）
    events: list[str] = field(default_factory=list)
    # 本 broker 建立過的所有節點（供「租戶是否還有其他節點」判斷）
    nodes: list[Node] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.operator_role != "irsa-node-broker":
            raise WrongOperatorRoleError(
                f"node-broker 必須以 irsa-node-broker 角色執行（實際：{self.operator_role}）"
            )
        self.iam = self.iam or MockIAMClient(self.policy)
        self.ec2 = self.ec2 or MockEC2Client(self.policy)
        self.ssm = self.ssm or MockSSMClient()
        self.tokens = self.tokens or TokenService(ssm=self.ssm)
        self.registry = self.registry or RegistrationRegistry()
        self.approvals = self.approvals or ApprovalStore()
        self.eip = self.eip or EipAllocator(approvals=self.approvals)

    # ------------------------------------------------------------------
    # 1.26 建立節點
    # ------------------------------------------------------------------
    def create_node(self, request: NodeRequest) -> Node:
        """接受請求（tenant、plan、os、容量）→ 建立角色／SG → RunInstances。"""
        if request.os not in SUPPORTED_OS:
            raise NodeBrokerError(f"不支援的 OS：{request.os}（支援 {SUPPORTED_OS}）")
        if not request.tenant:
            raise NodeBrokerError("缺少租戶")

        # 1. tenant-<租戶> 角色：必須帶 permissions boundary，否則 IAM 拒絕
        role = self.iam.create_role(request.tenant, boundary_arn=TENANT_BOUNDARY_ARN)

        # 2. 租戶專屬安全群組
        sg = self.ec2.create_security_group(request.tenant)

        # 3. 只能用租戶 Launch Template；OS 為參數
        lt = self.ec2.tenant_launch_template(request.tenant, request.os)

        # 4. user-data 不含 token（policy 內再驗證一次）
        self.policy.assert_user_data_clean(_USER_DATA)

        # 5. RunInstances（mock；限制由 ec2 client 與 policy 強制）
        inst = self.ec2.run_instances(
            tenant=request.tenant,
            launch_template_id=lt.launch_template_id,
            instance_role_arn=role.arn,
            user_data=_USER_DATA,
            tags={"Name": f"dedicated-{request.tenant}", "plan": request.plan},
        )
        self.events.append(f"run_instances:{inst.instance_id}")

        node = Node(
            instance_id=inst.instance_id,
            tenant=request.tenant,
            plan=request.plan,
            os=request.os,
            instance_type=request.instance_type,
            instance_role_arn=role.arn,
            launch_template_id=lt.launch_template_id,
            security_group_id=sg["id"],
        )
        # 本 broker 建立過的所有節點（供「租戶是否還有其他節點」判斷）
        self.nodes.append(node)
        # 6. 啟動前（節點出現前）登錄預期的實例 ID 與租戶（DoD 1.27a）
        self.registry.register(inst.instance_id, request.tenant)
        self.events.append(f"register:{inst.instance_id}")
        return node

    # ------------------------------------------------------------------
    # 1.27 token 交付與健康
    # ------------------------------------------------------------------
    def mark_running(self, node: Node) -> Node:
        """模擬實例進入 running 狀態。"""
        if node.state != "launching":
            raise NodeBrokerError(f"節點 {node.instance_id} 狀態不符：{node.state}")
        self.ec2.set_running(node.instance_id)
        node.state = "running"
        self.events.append(f"running:{node.instance_id}")
        return node

    def deliver_token(self, node: Node) -> str:
        """實例 running 後建 15 分鐘 token，經 SSM Run Command 寫入並啟動 agent。"""
        if node.state != "running":
            raise NodeBrokerError(
                f"只有 running 實例可交付 token（{node.instance_id} 狀態：{node.state}）"
            )
        # 政策層（部署層模拟）先验証 TTL 上限，再進入 TokenService 第一層守
        self.policy.assert_token_ttl(TOKEN_TTL_SECONDS)
        tok = self.tokens.create(ttl_seconds=TOKEN_TTL_SECONDS)
        inst = self.ec2.get(node.instance_id)
        cmd_id = self.tokens.deliver(
            tok,
            node.instance_id,
            instance_tags={node.instance_id: [{"Key": "tenant", "Value": inst.tenant}]},
        )
        node.token_id = tok.token_id
        node.state = "token-delivered"
        self.events.append(f"token-deliver:{node.instance_id}:{cmd_id}")
        return cmd_id

    def on_node_appear(self, node: Node) -> None:
        """Node 出現在叢集：核對登錄表後立即刪除 token（DoD 1.27／1.27a）。"""
        registered_tenant = self.registry.tenant_of(node.instance_id)
        if registered_tenant != node.tenant:
            # 不在登錄表或租戶不符 → 不交付信任，告警並維持 taint（attestor 侧處理）
            raise NodeBrokerError(
                f"節點 {node.instance_id} 不在登錄表或租戶不符"
                f"（登錄：{registered_tenant!r}，請求：{node.tenant!r}）"
            )
        if node.token_id:
            self.tokens.revoke(node.token_id)
            self.events.append(f"token-revoke:{node.instance_id}")
        node.state = "ready"
        self.events.append(f"ready:{node.instance_id}")

    def replace_if_unhealthy(self, node: Node, *, healthy: bool) -> Node | None:
        """健康檢查失敗自動替換：回收舊實例 → 建新實例 → 交付新 token。"""
        if healthy:
            return None
        old_request = NodeRequest(
            tenant=node.tenant,
            plan=node.plan,
            os=node.os,
            instance_type=node.instance_type,
        )
        self.retire(node, reason="health-check-failed")
        new_node = self.create_node(old_request)
        self.mark_running(new_node)
        self.deliver_token(new_node)
        return new_node

    # ------------------------------------------------------------------
    # 1.28 回收與 EIP 例外
    # ------------------------------------------------------------------
    def drain(self, node: Node) -> None:
        """drain：標記不可排程並移出（mock）。"""
        if node.state not in ("ready", "token-delivered", "running"):
            raise NodeBrokerError(f"無法 drain 狀態 {node.state} 的節點")
        node.state = "draining"
        self.events.append(f"drain:{node.instance_id}")

    def retire(self, node: Node, *, reason: str = "unsubscribe") -> None:
        """退租回收：drain → 終止 → 刪 IAM／SG／登錄（DoD 1.28）。"""
        self.drain(node)
        # 終止實例
        self.ec2.terminate(node.instance_id)
        self.events.append(f"terminate:{node.instance_id}")
        # 刪登錄（attestor 不再認可此實例）
        self.registry.unregister(node.instance_id)
        self.events.append(f"unregister:{node.instance_id}")
        # 刪安全群組
        self.ec2.delete_security_group(node.security_group_id)
        self.events.append(f"delete-sg:{node.security_group_id}")
        # 釋放 EIP 與 external-dns 記錄（若有；核准軌跡保留供稽核）
        if node.eip_allocation_id:
            self.eip.release(node.eip_allocation_id)  # DNS 記錄隨 release 移除
            self.ec2.clear_eip(node.instance_id)
            self.events.append(f"release-eip:{node.instance_id}:{node.eip_allocation_id}")
            node.eip_allocation_id = None
        # 刪 IAM 角色（僅當該租戶沒有其他活躍節點）
        if not any(
            n.tenant == node.tenant and n.state != "terminated"
            for n in self.nodes
            if n.instance_id != node.instance_id
        ):
            role_name = tenant_role_name(node.tenant)
            if role_name in {r.name for r in self.iam.list_roles()}:
                self.iam.delete_role(role_name)
                self.events.append(f"delete-role:{role_name}")
        # 殘留 token 一併撤銷
        if node.token_id:
            self.tokens.revoke(node.token_id)
        node.state = "terminated"
        self.events.append(f"retire:{node.instance_id}:{reason}")

    def request_eip(self, node: Node, *, app: str, user: str) -> str:
        """EIP 例外：只有營運者核准紀錄存在時才配置（DoD 1.28）。"""
        alloc = self.eip.request_eip(node.tenant, app, user, instance_id=node.instance_id)
        self.ec2.attach_eip(node.instance_id, alloc.allocation_id)
        # 安全群組只開核准的埠（DoD 1.28：EIP 例外放公開子網路＋限定埠）
        if alloc.approved_ports:
            self.ec2.set_sg_allowed_ports(node.security_group_id, alloc.approved_ports)
        node.eip_allocation_id = alloc.allocation_id
        self.events.append(f"eip:{node.instance_id}:{alloc.allocation_id}")
        return alloc.allocation_id

    # ------------------------------------------------------------------
    # 輔助
    # ------------------------------------------------------------------