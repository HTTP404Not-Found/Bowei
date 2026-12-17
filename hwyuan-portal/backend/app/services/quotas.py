"""方案配額／大小上限檢制服務（工作包 Z，任務 1.11a）。

DoD（tasks.md 1.11a）後端落點：**超過方案映像大小上限時部署精靈拒絕**、
卷（PVC）大小上限驗証。叢集層（根磁碟大小、kubelet eviction 門檻、
LimitRange ephemeral-storage、寫爆驱逐）屬 gitops/operators 范疇，
不在本服務（見 WORKPKG-Z.md）。

上限來源：``data/plans.yaml``
- ``image_max_size_mb``   映像壓縮後大小上限（既有欄位）
- ``volume_max_size_gib`` 單一卷大小上限（工作包 Z 新增，【推定】值待確認）
- ``max_custom_domains``   自訂網域數量上限（工作包 NZ／2.4 新增，【推定】值待 owner 確認）

租戶未绑定方案（``tenant.plan_id`` 為 None）時，以 ``shared-mini``
為默认方案（plans.yaml：新帳號預設且未驗證只能用 shared-mini）。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from app.models import Tenant
from app.services.plans_data import get_plan

DEFAULT_PLAN_ID = "shared-mini"


class QuotaViolation(Exception):
    """超過方案上限。API 層轉為 422。"""

    def __init__(self, *, kind: str, size: int, limit: int, unit: str,
                 plan_id: str):
        self.kind = kind
        self.size = size
        self.limit = limit
        self.unit = unit
        self.plan_id = plan_id
        super().__init__(
            f"{kind} 大小 {size}{unit} 超過方案 {plan_id} 上限 {limit}{unit}")


@dataclass
class PlanLimits:
    plan_id: str
    max_apps: Optional[int] = None
    image_max_size_mb: Optional[int] = None
    volume_max_size_gib: Optional[int] = None
    requests_storage_gib: Optional[int] = None
    max_custom_domains: Optional[int] = None


def resolve_plan_id(tenant: Tenant) -> str:
    """租戶绑定的方案；未绑定回默认方案 shared-mini。"""
    return tenant.plan_id or DEFAULT_PLAN_ID


def get_plan_limits(tenant: Tenant) -> PlanLimits:
    plan = get_plan(resolve_plan_id(tenant))
    if plan is None:
        # plans.yaml 被改壞或方案代號失效：不猜測，直接報錯
        raise QuotaViolation(
            kind="plan", size=0, limit=0, unit="", plan_id=resolve_plan_id(tenant))
    quota = plan.get("quota") or {}
    return PlanLimits(
        plan_id=plan["id"],
        max_apps=plan.get("max_apps"),
        image_max_size_mb=plan.get("image_max_size_mb"),
        volume_max_size_gib=plan.get("volume_max_size_gib"),
        requests_storage_gib=quota.get("requests_storage_gib"),
        max_custom_domains=plan.get("max_custom_domains"),
    )


def check_image_size(tenant: Tenant, size_mb: int) -> PlanLimits:
    """映像大小上限驗証；超過擲 ``QuotaViolation``（API → 422）。"""
    limits = get_plan_limits(tenant)
    if limits.image_max_size_mb is not None and size_mb > limits.image_max_size_mb:
        raise QuotaViolation(
            kind="image", size=size_mb, limit=limits.image_max_size_mb,
            unit="MB", plan_id=limits.plan_id)
    return limits


def check_volume_size(tenant: Tenant, size_gib: int) -> PlanLimits:
    """卷（PVC）大小上限驗証；超過擲 ``QuotaViolation``（API → 422）。"""
    limits = get_plan_limits(tenant)
    if limits.volume_max_size_gib is not None and size_gib > limits.volume_max_size_gib:
        raise QuotaViolation(
            kind="volume", size=size_gib, limit=limits.volume_max_size_gib,
            unit="GiB", plan_id=limits.plan_id)
    return limits


def check_domain_count(tenant: Tenant, count: int) -> PlanLimits:
    """自訂網域數量上限驗証（工作包 NZ／2.4）；超過擲 ``QuotaViolation``（API → 422）。

    ``count`` 為「含欲新增網域在內」的总數；上限來源 plans.yaml
    ``max_custom_domains``（可選欄位；未設定時不限制，向後相容）。
    """
    limits = get_plan_limits(tenant)
    if limits.max_custom_domains is not None and count > limits.max_custom_domains:
        raise QuotaViolation(
            kind="自訂網域數量", size=count, limit=limits.max_custom_domains,
            unit="個", plan_id=limits.plan_id)
    return limits


def check_app_count(tenant: Tenant, count: int,
                    plan_id: Optional[str] = None) -> PlanLimits:
    """租戶應用總量配額驗証（工作包 W4b／1.53）；超過擲 ``QuotaViolation``（API → 422）。

    ``count`` 為「含欲新增应用在內」的租戶現有應用總數（软刪除不計）；
    上限來源 plans.yaml ``max_apps``（可選欄位；未設定時不限制，向後相容）。
    ``plan_id`` 覆寫：建立应用时带 ``body.plan`` 则以所选方案为准；
    否则以租户绑定方案（未绑定回 ``shared-mini``，同 ``resolve_plan_id``）。
    """
    pid = plan_id or resolve_plan_id(tenant)
    plan = get_plan(pid)
    if plan is None:
        # plans.yaml 被改壞或方案代號失效：不猜測，直接報錯
        raise QuotaViolation(
            kind="plan", size=0, limit=0, unit="", plan_id=pid)
    max_apps = plan.get("max_apps")
    if max_apps is not None and count > max_apps:
        raise QuotaViolation(
            kind="租戶應用總量", size=count, limit=max_apps,
            unit="個", plan_id=pid)
    return PlanLimits(plan_id=pid, max_apps=max_apps)


# ---------- 工作包 UC：方案資源上限（plans.yaml limits.container.max） ----------


def parse_cpu_to_millicores(value: str) -> int:
    """plans.yaml CPU 值（``"500m"``／``"0.5"``／``"2"``）→ 毫核（int）。"""
    text = str(value).strip()
    if text.endswith("m"):
        return int(float(text[:-1]))
    return int(round(float(text) * 1000))


def parse_memory_to_mib(value: str) -> int:
    """plans.yaml 記憶體值（``"1Gi"``／``"512Mi"``）→ MiB（int）。"""
    import re

    text = str(value).strip()
    match = re.match(r"^(\d+(?:\.\d+)?)\s*(Ti|Gi|Mi|Ki|G|M|K)?[Ii]?$", text)
    if not match:
        raise ValueError(f"無法解析記憶體值：{value!r}")
    amount = float(match.group(1))
    unit = (match.group(2) or "Mi").upper()
    # 按首字母取換算因子（Gi／G／gib 皆归 G；Mi／M 归 M）
    factor = {"K": 1 / 1024, "M": 1, "G": 1024, "T": 1024 * 1024}[unit[0]]
    return int(round(amount * factor))


def get_plan_resource_caps(plan_id: str) -> Optional[tuple[int, int]]:
    """單一副本資源上限（plans.yaml ``limits.container.max``）→ ``(cpu_millicores, memory_mb)``。

    方案不存在回 ``None``（呼叫端自行決定 404／422）。
    """
    plan = get_plan(plan_id)
    if plan is None:
        return None
    container_max = ((plan.get("limits") or {}).get("container") or {}).get("max") or {}
    cpu = container_max.get("cpu")
    memory = container_max.get("memory")
    if cpu is None or memory is None:
        return None
    return parse_cpu_to_millicores(cpu), parse_memory_to_mib(memory)


def check_app_resources(plan_id: str, cpu_millicores: int, memory_mb: int) -> None:
    """部署請求的每副本資源不得超過所選方案上限（工作包 UC）；超過擲 ``QuotaViolation``。"""
    caps = get_plan_resource_caps(plan_id)
    if caps is None:
        return
    max_cpu, max_mem = caps
    if cpu_millicores > max_cpu:
        raise QuotaViolation(
            kind="cpu", size=cpu_millicores, limit=max_cpu,
            unit="m", plan_id=plan_id)
    if memory_mb > max_mem:
        raise QuotaViolation(
            kind="memory", size=memory_mb, limit=max_mem,
            unit="MB", plan_id=plan_id)
