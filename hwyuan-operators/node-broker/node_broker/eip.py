"""EIP 例外（DoD 1.28）：只有營運者核准的申請存在時才配置。

核准後：節點放進專用公開子網路並綁 EIP；external-dns 建
`<應用>-<用戶>.node.hwyuan.uk`；安全群組只開核准的埠。
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field

from .errors import EipNotApprovedError

_EIP_SEQ = itertools.count(1)


@dataclass(frozen=True)
class Approval:
    approval_id: str
    tenant: str
    app: str
    ports: tuple[int, ...]  # 核准的連接埠範圍
    approved_by: str  # 營運者


@dataclass
class ApprovalStore:
    approvals: list[Approval] = field(default_factory=list)

    def approve(self, tenant: str, app: str, ports: tuple[int, ...], approved_by: str) -> Approval:
        approval = Approval(
            approval_id=f"apv-{len(self.approvals) + 1:04d}",
            tenant=tenant,
            app=app,
            ports=tuple(ports),
            approved_by=approved_by,
        )
        self.approvals.append(approval)
        return approval

    def find(self, tenant: str, app: str) -> Approval | None:
        for a in self.approvals:
            if a.tenant == tenant and a.app == app:
                return a
        return None


@dataclass
class EipAllocation:
    allocation_id: str
    tenant: str
    app: str
    dns_name: str
    instance_id: str | None = None
    approved_ports: tuple[int, ...] = ()


@dataclass
class EipAllocator:
    approvals: ApprovalStore
    allocations: list[EipAllocation] = field(default_factory=list)
    dns_records: list[str] = field(default_factory=list)  # external-dns 建立的記錄

    def request_eip(self, tenant: str, app: str, user: str, instance_id: str | None = None) -> EipAllocation:
        """沒有核准紀錄時拒絕配置（DoD 1.28）。"""
        approval = self.approvals.find(tenant, app)
        if approval is None:
            raise EipNotApprovedError(
                f"EIP 配置被拒：租戶 {tenant} 應用 {app} 沒有營運者核准紀錄"
            )
        alloc = EipAllocation(
            allocation_id=f"eipat-{next(_EIP_SEQ):04d}",
            tenant=tenant,
            app=app,
            dns_name=f"{app}-{user}.node.hwyuan.uk",
            instance_id=instance_id,
            approved_ports=approval.ports,
        )
        self.allocations.append(alloc)
        # external-dns 建 <應用>-<用戶>.node.hwyuan.uk
        self.dns_records.append(alloc.dns_name)
        return alloc

    def release(self, allocation_id: str) -> EipAllocation | None:
        """回收時釋放 EIP 配置並移除 external-dns 記錄（避免持續計費與殭屍 DNS）。

        核准紀錄（ApprovalStore）保留——那是營運者核准軌跡，供稽核。
        """
        for i, alloc in enumerate(self.allocations):
            if alloc.allocation_id == allocation_id:
                self.allocations.pop(i)
                if alloc.dns_name in self.dns_records:
                    self.dns_records.remove(alloc.dns_name)
                return alloc
        return None