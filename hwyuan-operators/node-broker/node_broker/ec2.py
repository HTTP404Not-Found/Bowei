"""EC2 mock：Launch Template 註冊、RunInstances、終止實例。

RunInstances 的限制（模擬 `ec2:LaunchTemplate` 條件與 PassRole）：
- 只能用「該租戶」的 Launch Template；
- instance role 必須是該租戶的 `tenant-<租戶>` 角色（`/tenant-nodes/*`、傳給 ec2）；
- user-data 不含 token。
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field

from .errors import LaunchTemplateNotAllowedError, NodeNotFound
from .policy import IamPolicy, tenant_role_name

_ID_SEQ = itertools.count(1)


@dataclass(frozen=True)
class LaunchTemplate:
    launch_template_id: str
    tenant: str
    os: str  # "linux" 或 "windows"


@dataclass
class Instance:
    instance_id: str
    launch_template_id: str
    instance_role_arn: str
    tenant: str
    os: str
    tags: dict[str, str]
    state: str = "pending"  # pending → running → terminated
    user_data: str = ""
    eip: str | None = None
    subnet: str = "private-dedicated"


@dataclass
class MockEC2Client:
    policy: IamPolicy
    templates: dict[str, LaunchTemplate] = field(default_factory=dict)
    instances: dict[str, Instance] = field(default_factory=dict)
    security_groups: dict[str, dict] = field(default_factory=dict)

    # --- 安全群組（DoD 1.26：建立租戶專屬安全群組；1.28：回收時刪除） ---
    def create_security_group(self, tenant: str, *, allowed_ports: tuple[int, ...] = ()) -> dict:
        sg_id = f"sg-{len(self.security_groups) + 1:04d}"
        self.security_groups[sg_id] = {
            "id": sg_id,
            "tags": {"tenant": tenant},
            "allowed_ports": tuple(allowed_ports),
        }
        return self.security_groups[sg_id]

    def delete_security_group(self, sg_id: str) -> None:
        self.security_groups.pop(sg_id, None)

    def register_launch_template(self, tenant: str, os: str) -> LaunchTemplate:
        """註冊租戶专属 Launch Template（1.25 産物；此處只記錄歸屬與 OS）。"""
        lt = LaunchTemplate(
            launch_template_id=f"lt-{next(_ID_SEQ):04d}",
            tenant=tenant,
            os=os,
        )
        self.templates[lt.launch_template_id] = lt
        return lt

    def run_instances(
        self,
        *,
        tenant: str,
        launch_template_id: str,
        instance_role_arn: str,
        user_data: str,
        tags: dict[str, str],
        subnet: str = "private-dedicated",
    ) -> Instance:
        # 1. 只能用租戶的 Launch Template（ec2:LaunchTemplate 條件）
        lt = self.templates.get(launch_template_id)
        if lt is None or lt.tenant != tenant:
            raise LaunchTemplateNotAllowedError(
                f"RunInstances 被拒：Launch Template {launch_template_id} "
                f"不屬於租戶 {tenant}（只能用租戶 Launch Template）"
            )
        # 2. user-data 不含 token
        self.policy.assert_user_data_clean(user_data)
        # 3. instance role 必須是該租戶角色（PassRole 限制）
        self.policy.assert_is_tenant_role(instance_role_arn, tenant)
        merged = {"tenant": tenant, **tags}
        inst = Instance(
            instance_id=f"i-{next(_ID_SEQ):04d}",
            launch_template_id=launch_template_id,
            instance_role_arn=instance_role_arn,
            tenant=tenant,
            os=lt.os,
            tags=merged,
            user_data=user_data,
            subnet=subnet,
        )
        self.instances[inst.instance_id] = inst
        return inst

    def set_running(self, instance_id: str) -> Instance:
        inst = self.get(instance_id)
        inst.state = "running"
        return inst

    def terminate(self, instance_id: str) -> Instance:
        inst = self.get(instance_id)
        inst.state = "terminated"
        return inst

    def attach_eip(self, instance_id: str, eip: str) -> Instance:
        inst = self.get(instance_id)
        inst.eip = eip
        inst.subnet = "public-dedicated"
        return inst

    def clear_eip(self, instance_id: str) -> Instance:
        """回收時解除 EIP 關聯（真實環境：終止實例後 EIP 仍保留並計費，須顯式釋放）。"""
        inst = self.get(instance_id)
        inst.eip = None
        return inst

    def set_sg_allowed_ports(self, sg_id: str, ports: tuple[int, ...]) -> dict:
        """EIP 核准後：安全群組只開核准的埠（DoD 1.28）。"""
        sg = self.security_groups.get(sg_id)
        if sg is None:
            raise NodeNotFound(sg_id)
        sg["allowed_ports"] = tuple(ports)
        return sg

    def get(self, instance_id: str) -> Instance:
        if instance_id not in self.instances:
            raise NodeNotFound(instance_id)
        return self.instances[instance_id]

    def list_instances(self) -> list[Instance]:
        return list(self.instances.values())

    def tenant_launch_template(self, tenant: str, os: str) -> LaunchTemplate:
        """取租戶＋OS 對應的 Launch Template；OS 為參數（DoD 1.26）。"""
        for lt in self.templates.values():
            if lt.tenant == tenant and lt.os == os:
                return lt
        # 尚未註冊則建立（測試與 broker 皆可用）
        return self.register_launch_template(tenant, os)


def role_name_for(tenant: str) -> str:  # 方便測試引用
    return tenant_role_name(tenant)