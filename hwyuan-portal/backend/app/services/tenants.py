"""Tenant creation flow (task 1.33)."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.config import settings
from app.models import Plan, Tenant, TrustLevel, Wallet
from app.services.subdomains import validate_username


class TenantCreateError(Exception):
    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


def create_tenant(db: Session, username: str, cognito_sub: str | None = None) -> Tenant:
    """First-login flow: validate username -> create tenant -> namespace
    and quota ready (wallet initialised, default quota from plan)."""
    vr = validate_username(username)
    if not vr.ok:
        raise TenantCreateError(vr.reason or "用戶名稱不合法")

    existing = db.query(Tenant).filter(Tenant.username == username).one_or_none()
    if existing is not None:
        raise TenantCreateError("用戶名稱已被使用")
    if cognito_sub is not None:
        dup = (
            db.query(Tenant)
            .filter(Tenant.cognito_sub == cognito_sub)
            .one_or_none()
        )
        if dup is not None:
            raise TenantCreateError("此 Cognito 帳號已建立租戶")

    # 1.33: quota comes from the default plan when one is seeded; the
    # hardcoded values below are the shared-mini fallback.
    plan = db.query(Plan).filter(Plan.code == "shared-mini").one_or_none()
    tenant = Tenant(
        username=username,
        namespace=f"t-{username}",
        trust_level=TrustLevel.NEW,
        cognito_sub=cognito_sub,
        plan_id=plan.id if plan is not None else None,
        quota_apps=plan.quota_apps if plan is not None else 5,
        quota_cpu=plan.quota_cpu if plan is not None else 2000,
        quota_memory_mb=plan.quota_memory_mb if plan is not None else 2048,
    )
    db.add(tenant)
    db.flush()  # get tenant.id
    db.add(Wallet(tenant_id=tenant.id, balance_cents=settings.signup_credit_cents))
    db.flush()
    return tenant
