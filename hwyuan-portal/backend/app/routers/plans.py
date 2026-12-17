"""方案清單查詢 API（工作包 UC，2026-12-17）。

背景：WORKPKG-UB 審計指出 /deploy 頁步驟 3 的方案按鈕是前端硬編碼
（僅「共享 M」可選、其余 disabled），造價 0.017/hr 亦為硬編碼。本 router
提供方案資料的唯一權威來源——``backend/data/plans.yaml``（task 2.22 資料层，
经 ``app.services.plans_data`` 驗證載入）：

- ``GET /v1/plans``         全部方案（公开，與 /v1/catalog 同层級；無需 token）。
- ``GET /v1/plans/{id}``    單一方案；不存在回 404。

價格语义（诚實原则）：``price_cents`` 為月基本價（分），plans.yaml 現况全部
為 ``null``（待 owner 確认，任務 3.10 成本模型）——本端點如實回 ``null``，
**不**注入任何推定單價；前端據此顯示空狀態。方案 publish 價格後（只需在
plans.yaml 填 ``price_cents``），前端無需改碼即自動顯示。

每副本資源上限（``max_cpu_millicores``／``max_memory_mb``）由
``limits.container.max`` 換算（與 ``services.quotas.get_plan_resource_caps``
同一解析逻辑），POST /v1/apps 的方案驗証與前端滑杆共用同一數據源。
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.schemas import PlanListOut, PlanOut
from app.services import quotas as quota_svc
from app.services.plans_data import get_all_plans, get_plan

router = APIRouter(prefix="/v1/plans", tags=["plans"])


def _plan_out(entry: dict) -> PlanOut:
    """plans.yaml 一笔 → PlanOut（資源上限換算；解析失敗不挡清單，上限给 0）。"""
    caps = quota_svc.get_plan_resource_caps(entry["id"])
    max_cpu, max_mem = caps if caps else (0, 0)
    return PlanOut(
        id=entry["id"],
        name=entry["name"],
        tier=entry["tier"],
        requires_verification=entry["requires_verification"],
        price_cents=entry.get("price_cents"),
        max_external_ports=entry["max_external_ports"],
        image_max_size_mb=entry["image_max_size_mb"],
        volume_max_size_gib=entry.get("volume_max_size_gib"),
        max_custom_domains=entry.get("max_custom_domains"),
        max_cpu_millicores=max_cpu,
        max_memory_mb=max_mem,
        quota=entry.get("quota") or {},
    )


@router.get("", response_model=PlanListOut)
def list_plans() -> PlanListOut:
    """全部方案（data/plans.yaml 驗證後的完整清單）。公开端點。"""
    entries = get_all_plans()
    return PlanListOut(count=len(entries), plans=[_plan_out(e) for e in entries])


@router.get("/{plan_id}", response_model=PlanOut)
def get_plan_detail(plan_id: str) -> PlanOut:
    """單一方案；plans.yaml 中不存在时回 404（不猜測、不 fallback）。"""
    entry = get_plan(plan_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"方案不存在：{plan_id}")
    return _plan_out(entry)