"""Registry credentials (task 1.36b skeleton).

Secret material is written to AWS Secrets Manager by the deployment
layer; the API stores only the reference and never returns plaintext.
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth import CurrentPrincipal
from app.db import get_db
from app.models import AuditLog, Registry, Tenant
from app.schemas import RegistryCreate, RegistryOut

router = APIRouter(prefix="/v1/registries", tags=["registries"])


def _tenant(principal, db: Session) -> Tenant:
    tenant = db.query(Tenant).filter(Tenant.cognito_sub == principal.sub).one_or_none()
    if tenant is None:
        raise HTTPException(status_code=404, detail="租戶尚未建立")
    return tenant


@router.post("", response_model=RegistryOut, status_code=201)
def create_registry(
    body: RegistryCreate,
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
):
    tenant = _tenant(principal, db)
    reg = Registry(
        tenant_id=tenant.id,
        name=body.name,
        registry_host=body.registry_host,
        secret_ref=body.secret_ref,
    )
    db.add(reg)
    db.add(
        AuditLog(
            tenant_id=tenant.id,
            actor=principal.sub,
            action="registry.create",
            target=body.registry_host,
        )
    )
    db.commit()
    db.refresh(reg)
    return reg


@router.get("", response_model=list[RegistryOut])
def list_registries(
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
):
    tenant = _tenant(principal, db)
    return db.query(Registry).filter(Registry.tenant_id == tenant.id).all()


@router.delete("/{registry_id}", status_code=204)
def delete_registry(
    registry_id: str,
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
):
    tenant = _tenant(principal, db)
    reg = (
        db.query(Registry)
        .filter(Registry.id == registry_id, Registry.tenant_id == tenant.id)
        .one_or_none()
    )
    if reg is None:
        raise HTTPException(status_code=404, detail="憑證不存在")
    db.add(
        AuditLog(
            tenant_id=tenant.id,
            actor=principal.sub,
            action="registry.delete",
            target=reg.registry_host,
        )
    )
    db.delete(reg)
    db.commit()
