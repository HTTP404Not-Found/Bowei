"""Custom domain endpoints (task 2.4).

Endpoints (all scoped to the authenticated tenant and one of its apps):
- POST   /v1/apps/{app_id}/domains            add + start verification
- GET    /v1/apps/{app_id}/domains            list
- POST   /v1/apps/{app_id}/domains/{id}:verify  run TXT/CNAME verification
- DELETE /v1/apps/{app_id}/domains/{id}       remove binding

WORKPKG-PR6（2026-12-18）：
- P1-5：DELETE 不再要求 app 存在——孤兒綁定（app 已刪除）可由
  tenant+domain_id 直接移除（原本 404「應用不存在」永久佔配額）。
- P1-4：verify 通過（active）後立即同步集群路由（DOMAIN_SYNC_ENABLED
  開啟時；背景任務 ``app.jobs.domain_sync`` 每輪收斂）。
"""
import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth import CurrentPrincipal
from app.db import get_db
from app.jobs import domain_sync as domain_sync_job
from app.models import App, AuditLog, CustomDomain, DomainStatus, Tenant
from app.schemas import DomainCreate, DomainOut, DomainVerifyOut
from app.services import domains as dom_svc
from app.services import quotas as quota_svc

router = APIRouter(prefix="/v1/apps", tags=["domains"])

logger = logging.getLogger(__name__)


def _get_tenant_for(principal, db: Session) -> Tenant:
    tenant = (
        db.query(Tenant).filter(Tenant.cognito_sub == principal.sub).one_or_none()
    )
    if tenant is None:
        raise HTTPException(status_code=404, detail="租戶尚未建立")
    return tenant


def _get_app(db: Session, tenant: Tenant, app_id: str) -> App:
    app = (
        db.query(App)
        .filter(App.id == app_id, App.tenant_id == tenant.id, App.deleted_at.is_(None))
        .one_or_none()
    )
    if app is None:
        raise HTTPException(status_code=404, detail="應用不存在")
    return app


def _get_domain(db: Session, tenant: Tenant, app_id: str, domain_id: str) -> CustomDomain:
    row = (
        db.query(CustomDomain)
        .filter(
            CustomDomain.id == domain_id,
            CustomDomain.app_id == app_id,
            CustomDomain.tenant_id == tenant.id,
        )
        .one_or_none()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="網域綁定不存在")
    return row


@router.post("/{app_id}/domains", response_model=DomainOut, status_code=201)
def add_domain(
    app_id: str,
    body: DomainCreate,
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
):
    tenant = _get_tenant_for(principal, db)
    _get_app(db, tenant, app_id)
    try:
        row = dom_svc.create_domain(
            db, tenant_id=tenant.id, app_id=app_id, domain=body.domain
        )
    except quota_svc.QuotaViolation as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.add(
        AuditLog(
            tenant_id=tenant.id,
            actor=principal.sub,
            action="domain.add",
            target=row.domain,
            detail={"app_id": app_id},
        )
    )
    db.commit()
    return row


@router.get("/{app_id}/domains", response_model=list[DomainOut])
def list_domains(
    app_id: str,
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
):
    tenant = _get_tenant_for(principal, db)
    _get_app(db, tenant, app_id)
    return (
        db.query(CustomDomain)
        .filter(CustomDomain.app_id == app_id, CustomDomain.tenant_id == tenant.id)
        .order_by(CustomDomain.created_at)
        .all()
    )


@router.post("/{app_id}/domains/{domain_id}:verify", response_model=DomainVerifyOut)
def verify_domain(
    app_id: str,
    domain_id: str,
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
):
    tenant = _get_tenant_for(principal, db)
    _get_app(db, tenant, app_id)
    row = _get_domain(db, tenant, app_id, domain_id)
    row = dom_svc.verify_domain(db, row)
    # WORKPKG-PR6 P1-4：active 後立即同步集群路由（best-effort；背景任務
    # 每輪也會收斂）。DOMAIN_SYNC_ENABLED 未開啟時跳過（維持離線骨架
    # 行為，不打 kubectl）。
    if row.status == DomainStatus.ACTIVE and domain_sync_job.routes_enabled():
        domain_sync_job.ensure_domain_route(db, row)
    db.add(
        AuditLog(
            tenant_id=tenant.id,
            actor=principal.sub,
            action="domain.verify",
            target=row.domain,
            detail={"status": row.status.value, "error": row.last_error},
        )
    )
    db.commit()
    return DomainVerifyOut(
        domain_id=row.id,
        domain=row.domain,
        status=row.status.value,
        detail=row.last_error or "驗證完成",
    )


@router.delete("/{app_id}/domains/{domain_id}", status_code=204)
def delete_domain(
    app_id: str,
    domain_id: str,
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
):
    tenant = _get_tenant_for(principal, db)
    # WORKPKG-PR6 P1-5：只依 tenant+domain_id 找綁定——app 已刪除時原本
    # _get_app 會 404，孤兒綁定永久無法移除（佔配額＋封鎖網域）。
    row = (
        db.query(CustomDomain)
        .filter(
            CustomDomain.id == domain_id,
            CustomDomain.tenant_id == tenant.id,
        )
        .one_or_none()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="網域綁定不存在")
    app = db.get(App, row.app_id)
    orphan = app is None or app.deleted_at is not None
    if not orphan and row.app_id != app_id:
        raise HTTPException(status_code=404, detail="網域綁定不存在")
    # WORKPKG-PR6 P1-4：best-effort 清掉此網域的集群路由（依名稱删除，
    # 不依賴 app；app 已刪除時這是唯一清理路徑）。未啟用時跳過。
    if domain_sync_job.routes_enabled():
        domain_sync_job.purge_domain_routes(row.domain, tenant.namespace)
    dom_svc.delete_domain(db, row)
    db.add(
        AuditLog(
            tenant_id=tenant.id,
            actor=principal.sub,
            action="domain.delete",
            target=row.domain,
            detail={"app_id": row.app_id, "orphan": orphan},
        )
    )
    db.commit()
