"""Usage summary endpoint (task 2.5).

GET /v1/usage/summary — per-tenant and per-app CPU / memory / traffic /
cost aggregation read from usage_records (metering pipeline, 1.43b) plus
the tenant plan base price. No live metrics fetching in the portal.

UA8（2026-12-17）：補暴露 ``period_start``／``period_end`` 查詢參數
（service 層本就支援，router 此前未接）——用量儀表板可指定統計窗口；
格式錯誤或窗口起 > 訖回 400。
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.auth import CurrentPrincipal
from app.db import get_db
from app.models import Tenant
from app.schemas import UsageSummaryOut
from app.services import usage as usage_svc

router = APIRouter(prefix="/v1/usage", tags=["usage"])


def _parse_iso_datetime(value: str, name: str) -> datetime:
    """解析 ISO 8601 日期／時間（無時區視同 UTC）；格式錯 → 400。"""
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail=f"{name} 須為 ISO 8601 日期或時間（例：2026-12-01、2026-12-01T00:00:00Z）",
        )
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


@router.get("/summary", response_model=UsageSummaryOut)
def usage_summary(
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
    app_id: str | None = Query(default=None, description="只統計單一應用"),
    period_start: str | None = Query(default=None, description="統計窗口起（ISO 8601，含）"),
    period_end: str | None = Query(default=None, description="統計窗口訖（ISO 8601，含）"),
):
    tenant = (
        db.query(Tenant).filter(Tenant.cognito_sub == principal.sub).one_or_none()
    )
    if tenant is None:
        raise HTTPException(status_code=404, detail="租戶尚未建立")
    ps = _parse_iso_datetime(period_start, "period_start") if period_start else None
    pe = _parse_iso_datetime(period_end, "period_end") if period_end else None
    if ps is not None and pe is not None and ps > pe:
        raise HTTPException(status_code=400, detail="period_start 不可晚於 period_end")
    result = usage_svc.summarize_tenant(db, tenant, period_start=ps, period_end=pe)
    if app_id is not None:
        result["apps"] = [a for a in result["apps"] if a["app_id"] == app_id]
    return UsageSummaryOut(**result)
