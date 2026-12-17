"""Custom domain endpoints (task 2.4).

Endpoints (all scoped to the authenticated tenant and one of its apps):
- POST   /v1/apps/{app_id}/domains            add + start verification
- GET    /v1/apps/{app_id}/domains            list
- POST   /v1/apps/{app_id}/domains/{id}:verify  run TXT/CNAME verification
- DELETE /v1/apps/{app_id}/domains/{id}       remove binding
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth import CurrentPrincipal
from app.db import get_db
from app.models import App, AuditLog, CustomDomain, Tenant
from app.schemas import DomainCreate, DomainOut, DomainVerifyOut
from app.services import domains as dom_svc
from app.services import quotas as quota_svc

router = APIRouter(prefix="/v1/apps", tags=["domains"])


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
    _get_app(db, tenant, app_id)
    row = _get_domain(db, tenant, app_id, domain_id)
    dom_svc.delete_domain(db, row)
    db.add(
        AuditLog(
            tenant_id=tenant.id,
            actor=principal.sub,
            action="domain.delete",
            target=row.domain,
        )
    )
    db.commit()
