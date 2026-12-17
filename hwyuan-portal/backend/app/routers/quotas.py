"""配額／大小上限查詢與驗証 API（工作包 Z，任務 1.11a）。

- ``GET  /v1/quotas/limits``  租戶所屬方案的大小上限（映像／卷／總儲存）。
- ``POST /v1/quotas/check``   部署精靈驗証：映像或卷大小是否超過方案上限，
  超過回 **422**（DoD：超過方案映像大小上限時部署精靈拒絕）。
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth import CurrentPrincipal
from app.db import get_db
from app.models import Tenant
from app.schemas import PlanLimitsOut, QuotaCheckOut, QuotaCheckRequest
from app.services import quotas as quota_svc

router = APIRouter(prefix="/v1/quotas", tags=["quotas"])


def _tenant_for(principal, db: Session) -> Tenant:
    tenant = db.query(Tenant).filter(
        Tenant.cognito_sub == principal.sub
    ).one_or_none()
    if tenant is None:
        raise HTTPException(status_code=404, detail="租戶尚未建立")
    return tenant


@router.get("/limits", response_model=PlanLimitsOut)
def get_limits(principal: CurrentPrincipal, db: Session = Depends(get_db)):
    tenant = _tenant_for(principal, db)
    limits = quota_svc.get_plan_limits(tenant)
    return PlanLimitsOut(
        plan_id=limits.plan_id,
        image_max_size_mb=limits.image_max_size_mb,
        volume_max_size_gib=limits.volume_max_size_gib,
        requests_storage_gib=limits.requests_storage_gib,
    )


@router.post("/check", response_model=QuotaCheckOut)
def check_quota(body: QuotaCheckRequest,
                principal: CurrentPrincipal,
                db: Session = Depends(get_db)):
    """驗証 kind=image（MB）或 kind=volume（GiB）是否超過方案上限。"""
    tenant = _tenant_for(principal, db)
    try:
        if body.kind == "image":
            limits = quota_svc.check_image_size(tenant, body.size)
            limit, unit = limits.image_max_size_mb, "MB"
        elif body.kind == "volume":
            limits = quota_svc.check_volume_size(tenant, body.size)
            limit, unit = limits.volume_max_size_gib, "GiB"
        else:
            raise HTTPException(
                status_code=422, detail="kind 需為 image 或 volume")
    except quota_svc.QuotaViolation as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return QuotaCheckOut(ok=True, kind=body.kind, size=body.size,
                         limit=limit if limit is not None else body.size,
                         unit=unit)