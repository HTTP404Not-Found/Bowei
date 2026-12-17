"""Tenant endpoints (task 1.33)."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth import CurrentPrincipal
from app.db import get_db
from app.models import Tenant
from app.schemas import TenantCreate, TenantOut
from app.services.tenants import TenantCreateError, create_tenant

router = APIRouter(prefix="/v1/tenants", tags=["tenants"])


@router.post("", response_model=TenantOut, status_code=201)
def register_tenant(
    body: TenantCreate,
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
):
    """First-login tenant creation: validate username, create tenant,
    namespace and quota ready."""
    try:
        tenant = create_tenant(db, body.username, cognito_sub=principal.sub)
    except TenantCreateError as exc:
        raise HTTPException(status_code=400, detail=exc.reason) from exc
    db.commit()
    db.refresh(tenant)
    return tenant


@router.get("/me", response_model=TenantOut)
def get_my_tenant(
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
):
    tenant = db.query(Tenant).filter(Tenant.cognito_sub == principal.sub).one_or_none()
    if tenant is None:
        raise HTTPException(status_code=404, detail="租戶尚未建立")
    return tenant


@router.get("/{username}", response_model=TenantOut)
def get_tenant(username: str, db: Session = Depends(get_db)):
    tenant = db.query(Tenant).filter(Tenant.username == username).one_or_none()
    if tenant is None:
        raise HTTPException(status_code=404, detail="租戶不存在")
    return tenant
