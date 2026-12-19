"""營運者刪除租戶。

同步階段只做快速的資料庫清理（立即回應）；叢集清理（Application／Deployment、
全部 Pod）與 Cognito 帳號刪除在背景執行緒 best-effort 進行——kubectl／Cognito
在叢集不穩時可能很慢，不能卡住 HTTP 請求（曾造成 15 秒逾時）。背景結果寫入
稽核紀錄 ``admin.tenant.cluster_cleanup``。
"""
from __future__ import annotations

import logging
import subprocess
import threading
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app.models import App, AuditLog, Base, LegalHold, Stack, Subdomain, Tenant
from app.services import app_reconciler
from app.services import subdomains as sub_svc
from app.services.cognito_admin import get_cognito_admin_client

logger = logging.getLogger(__name__)


class TenantPurgeBlocked(Exception):
    """租戶受法務保全（legal hold）保護，不可刪除。"""


@dataclass
class PurgeResult:
    tenant_id: str
    username: str
    namespace: str
    apps_removed: int = 0
    cleanup: str = "background"  # 叢集／Cognito 清理在背景進行


def _delete_all_namespace_pods(namespace: str) -> list[str]:
    """kubectl 強制刪除租戶 namespace 內所有 pod（含卡 Terminating 的）。

    只有 ``PORTAL_CLUSTER_BACKEND=kubectl`` 才真的執行；預設 mock 不動叢集。
    """
    import os

    if os.environ.get("PORTAL_CLUSTER_BACKEND", "mock").lower() != "kubectl":
        return []
    proc = subprocess.run(
        ["kubectl", "delete", "pod", "--all", "-n", namespace,
         "--force", "--grace-period=0", "--wait=false"],
        capture_output=True, text=True, timeout=60,
    )
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout).strip()[:300])
    return [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]


def _spawn(fn) -> None:
    """背景執行（測試可替換成同步執行）。"""
    threading.Thread(target=fn, name="tenant-purge", daemon=True).start()


def _cluster_cleanup(names: list[str], namespace: str, cognito_sub: str | None,
                     username: str, operator_sub: str) -> None:
    """背景：移除 Application／Deployment、強刪全部 Pod、刪 Cognito 帳號。"""
    from app.db import SessionLocal

    errors: list[str] = []
    pods: list[str] = []
    try:
        client = app_reconciler.get_argocd_client()
        for name in names:
            try:
                client.delete(name)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"app {name}: {exc}"[:300])
        try:
            pods = _delete_all_namespace_pods(namespace)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"namespace pods: {exc}"[:300])
        cognito_deleted = False
        if cognito_sub:
            try:
                cognito_deleted = bool(get_cognito_admin_client().delete_user(cognito_sub))
            except Exception as exc:  # noqa: BLE001
                errors.append(f"cognito: {exc}"[:300])
    except Exception as exc:  # noqa: BLE001
        errors.append(f"cleanup: {exc}"[:300])
        cognito_deleted = False
    logger.info("tenant %s cluster cleanup done: %d pods, errors=%s", username, len(pods), errors)
    db = SessionLocal()
    try:
        db.add(AuditLog(tenant_id=None, actor=operator_sub, action="admin.tenant.cluster_cleanup",
                        target=username, detail={"namespace": namespace, "applications": names,
                        "pods_deleted": len(pods), "cognito_deleted": cognito_deleted, "errors": errors}))
        db.commit()
    finally:
        db.close()


def purge_tenant(db: Session, tenant: Tenant, operator_sub: str) -> PurgeResult:
    held = (
        db.query(LegalHold)
        .filter(LegalHold.tenant_id == tenant.id, LegalHold.released_at.is_(None))
        .count()
    )
    if held:
        raise TenantPurgeBlocked("租戶有未解除的法務保全，無法刪除")

    result = PurgeResult(tenant.id, tenant.username, tenant.namespace)
    tenant_id, namespace, cognito_sub = tenant.id, tenant.namespace, tenant.cognito_sub

    # 1. 先在資料庫還在時，盤點要從叢集移除的 Application 名稱
    apps = db.query(App).filter(App.tenant_id == tenant_id).all()
    names: list[str] = []
    for app in apps:
        spec = app_reconciler.spec_for(db, app)
        if spec is not None:
            names.append(spec.name)
    from app.services.stack_deploy import service_app_name

    for stack in db.query(Stack).filter(Stack.tenant_id == tenant_id).all():
        for svc in (stack.definition or {}).get("services", []):
            names.append(service_app_name(tenant, stack.name, str(svc.get("name") or "")))
    result.apps_removed = len(apps)
    username = tenant.username

    # 2. 資料庫：釋放 subdomain、刪除所有帶 tenant_id 的列
    for sub in db.query(Subdomain).filter(Subdomain.tenant_id == tenant_id).all():
        sub_svc.release_subdomain(db, sub)
    db.flush()

    app_ids = [a.id for a in apps]
    for table in reversed(Base.metadata.sorted_tables):
        cols = table.c
        if table.name in ("tenants", "audit_logs", "legal_holds"):
            continue
        if table.name == "abuse_reports":
            from sqlalchemy import or_

            cond = cols.target_tenant_id == tenant_id
            if app_ids:
                cond = or_(cond, cols.target_app_id.in_(app_ids))
            db.execute(table.delete().where(cond))
        elif "tenant_id" in cols:
            db.execute(table.delete().where(cols.tenant_id == tenant_id))
        elif "app_id" in cols and app_ids:
            db.execute(table.delete().where(cols.app_id.in_(app_ids)))
    # 稽核紀錄保留（解除租戶關聯），legal_holds 已釋放者一併解除關聯
    db.execute(
        AuditLog.__table__.update().where(AuditLog.tenant_id == tenant_id).values(tenant_id=None)
    )
    db.execute(
        LegalHold.__table__.update().where(LegalHold.tenant_id == tenant_id).values(tenant_id=None)
    )
    db.expire_all()
    db.delete(db.get(Tenant, tenant_id))
    db.add(
        AuditLog(
            tenant_id=None,
            actor=operator_sub,
            action="admin.tenant.delete",
            target=result.username,
            detail={
                "tenant_id": tenant_id,
                "namespace": namespace,
                "apps": result.apps_removed,
                "applications": names,
            },
        )
    )
    db.commit()

    # 3. 叢集與 Cognito 清理丟到背景，不阻塞回應
    _spawn(lambda: _cluster_cleanup(names, namespace, cognito_sub, username, operator_sub))
    return result
