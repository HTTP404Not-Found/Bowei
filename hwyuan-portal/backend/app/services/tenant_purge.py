"""營運者刪除租戶：先清叢集（Application／Deployment 與全部 Pod），再清資料庫與 Cognito。

叢集清理皆 best-effort（單步失敗記錄在回傳 ``errors``，不中斷後續步驟），
避免叢集暫時不可用時租戶永遠刪不掉；資料庫清理則一定執行。
"""
from __future__ import annotations

import logging
import subprocess
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app.models import App, AuditLog, Base, LegalHold, Stack, Subdomain, Tenant
from app.services import app_reconciler, k8s_app_ops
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
    pods_deleted: list[str] = field(default_factory=list)
    cognito_deleted: bool = False
    errors: list[str] = field(default_factory=list)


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

    # 1. 叢集：移除每個 app／堆疊服務的 Application，再強刪其 Pod
    apps = db.query(App).filter(App.tenant_id == tenant_id).all()
    client = app_reconciler.get_argocd_client()
    ops = k8s_app_ops.get_app_ops()
    for app in apps:
        try:
            spec = app_reconciler.spec_for(db, app)
            if spec is None and (app.run_options or {}).get("stack_id"):
                continue  # 堆疊服務於下方依 stack 刪除
            if spec is not None:
                client.delete(spec.name)
        except Exception as exc:  # noqa: BLE001
            result.errors.append(f"app {app.name}: {exc}"[:300])
        try:
            res = ops.force_delete_app_pods(app, namespace)
            result.pods_deleted += list(res.get("deleted") or [])
        except Exception as exc:  # noqa: BLE001
            result.errors.append(f"pods {app.name}: {exc}"[:300])
    from app.services.stack_deploy import delete_stack_applications

    for stack in db.query(Stack).filter(Stack.tenant_id == tenant_id).all():
        _names, err = delete_stack_applications(tenant, stack)
        if err:
            result.errors.append(f"stack {stack.name}: {err}")
    # 2. 保底：namespace 內所有剩餘 Pod 一律強刪
    try:
        result.pods_deleted += _delete_all_namespace_pods(namespace)
    except Exception as exc:  # noqa: BLE001
        result.errors.append(f"namespace pods: {exc}"[:300])
    result.apps_removed = len(apps)

    # 3. Cognito：刪除登入帳號，避免同一人重新註冊再領新用戶額度
    if cognito_sub:
        try:
            result.cognito_deleted = bool(get_cognito_admin_client().delete_user(cognito_sub))
        except Exception as exc:  # noqa: BLE001
            result.errors.append(f"cognito: {exc}"[:300])

    # 4. 資料庫：釋放 subdomain、刪除所有帶 tenant_id 的列
    for sub in db.query(Subdomain).filter(Subdomain.tenant_id == tenant_id).all():
        try:
            sub_svc.release_subdomain(db, sub)
        except Exception as exc:  # noqa: BLE001
            result.errors.append(f"subdomain {sub.fqdn}: {exc}"[:300])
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
                "pods_deleted": len(result.pods_deleted),
                "cognito_deleted": result.cognito_deleted,
                "errors": result.errors,
            },
        )
    )
    db.commit()
    return result
