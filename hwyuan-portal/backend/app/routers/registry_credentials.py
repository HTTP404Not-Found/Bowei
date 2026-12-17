"""Registry 憑證生命週期端點（任務 1.36b 補完）。

與 ``app/routers/registries.py``（骨架 CRUD）互補：

- ``PUT    /v1/registries/{registry_id}/credentials``
  收錄 username/password（明文僅此 request 存在），寫入 Secrets Manager，
  DB 只更新 ``secret_ref``；回應**絕不含明文**。
- ``GET    /v1/registries/{registry_id}/credentials``
  查看憑證狀態（reference、是否存在、是否已 revoke）；絕不含明文。
- ``DELETE /v1/registries/{registry_id}/credentials``
  revoke：从 Secrets Manager 刪除 secret＋清空 ``secret_ref``＋audit log；
  之後 ``resolve_credential()`` 拋 ``CredentialUnavailable``（刪除後不能再用）。

镜像拉取路徑（reconciler 等）用 ``resolve_credential()`` 取明文，
該函式不 exposed 為任何 HTTP 端點。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import CurrentPrincipal
from app.db import get_db
from app.models import AuditLog, Registry, Tenant
from app.services import secrets_manager
from app.services.secrets_manager import SecretsManagerClient

router = APIRouter(prefix="/v1/registries", tags=["registry-credentials"])


class RegistryCredentialPut(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=1024)


class RegistryCredentialStatus(BaseModel):
    registry_id: str
    secret_ref: str
    exists: bool
    revoked: bool


class CredentialUnavailable(RuntimeError):
    """憑證已刪除或不存在於 Secrets Manager（刪除後不能再用）。"""


def get_secret_client() -> SecretsManagerClient:
    """FastAPI dependency；測試可用 ``dependency_overrides`` 注入。"""
    return secrets_manager.get_client()


def _owned_registry(
    principal, db: Session, registry_id: str
) -> tuple[Tenant, Registry]:
    tenant = (
        db.query(Tenant).filter(Tenant.cognito_sub == principal.sub).one_or_none()
    )
    if tenant is None:
        raise HTTPException(status_code=404, detail="租戶尚未建立")
    reg = (
        db.query(Registry)
        .filter(Registry.id == registry_id, Registry.tenant_id == tenant.id)
        .one_or_none()
    )
    if reg is None:
        raise HTTPException(status_code=404, detail="registry 不存在")
    return tenant, reg


def _status(reg: Registry, client: SecretsManagerClient) -> RegistryCredentialStatus:
    revoked = not reg.secret_ref
    exists = (not revoked) and client.secret_exists(reg.secret_ref)
    return RegistryCredentialStatus(
        registry_id=reg.id,
        secret_ref=reg.secret_ref,
        exists=exists,
        revoked=revoked,
    )


@router.put("/{registry_id}/credentials", response_model=RegistryCredentialStatus)
def put_credentials(
    registry_id: str,
    body: RegistryCredentialPut,
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
    client: SecretsManagerClient = Depends(get_secret_client),
) -> RegistryCredentialStatus:
    """寫入／輪換憑證：明文進 Secrets Manager，DB 只留 reference。"""
    tenant, reg = _owned_registry(principal, db, registry_id)
    name = secrets_manager.secret_name_for(reg.tenant_id, reg.id)
    payload = {
        "username": body.username,
        "password": body.password,
        "registry_host": reg.registry_host,
    }
    ref = client.put_secret(name, payload)
    reg.secret_ref = ref
    db.add(
        AuditLog(
            tenant_id=tenant.id,
            actor=principal.sub,
            action="registry.credentials.put",
            target=reg.registry_host,
        )
    )
    db.commit()
    return _status(reg, client)


@router.get("/{registry_id}/credentials", response_model=RegistryCredentialStatus)
def get_credentials(
    registry_id: str,
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
    client: SecretsManagerClient = Depends(get_secret_client),
) -> RegistryCredentialStatus:
    """只回狀態；任何情況下都不回明文。"""
    _tenant, reg = _owned_registry(principal, db, registry_id)
    return _status(reg, client)


@router.delete("/{registry_id}/credentials", response_model=RegistryCredentialStatus)
def delete_credentials(
    registry_id: str,
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
    client: SecretsManagerClient = Depends(get_secret_client),
) -> RegistryCredentialStatus:
    """revoke 憑證：刪除 SM secret、清空 secret_ref（冪等）。"""
    tenant, reg = _owned_registry(principal, db, registry_id)
    if reg.secret_ref:
        client.delete_secret(reg.secret_ref)
        reg.secret_ref = ""
        db.add(
            AuditLog(
                tenant_id=tenant.id,
                actor=principal.sub,
                action="registry.credentials.delete",
                target=reg.registry_host,
            )
        )
        db.commit()
    return _status(reg, client)


def resolve_credential(
    db: Session,
    registry_id: str,
    client: SecretsManagerClient | None = None,
) -> dict:
    """供内部拉取路徑使用：回傳明文 payload。

    registry 不存在、已 revoke（``secret_ref`` 空）或 SM 中 secret 已刪除
    → ``CredentialUnavailable``。这就是「刪除後不能再用」的 Enforcement point。
    """
    client = client or secrets_manager.get_client()
    reg = db.query(Registry).filter(Registry.id == registry_id).one_or_none()
    if reg is None or not reg.secret_ref:
        raise CredentialUnavailable("registry 憑證不存在或已 revoke")
    payload = client.get_secret(reg.secret_ref)
    if payload is None:
        raise CredentialUnavailable("Secrets Manager 中無對應 secret（已刪除）")
    return payload