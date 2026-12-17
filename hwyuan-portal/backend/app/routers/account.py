"""帳號刪除／資料匯出端點（task 2.24）。

- ``GET /v1/export``          匯出租戶的 apps、settings 與自身稽核紀錄（JSON）。
- ``DELETE /v1/tenants/me``   回傳清理任務清單（namespace、ECR prefix、
  secrets、DNS）。**不真刪**：只列出後續清理程序要執行的 task list，
  資料庫不做任何刪除，僅寫一筆 audit log。
- ``GET /v1/tenants/me/audit-logs``  租戶自身範圍之稽核紀錄（2.23 §3.6.1；
  亦為 account-deletion.md §3.1 下載包之 audit.json 內容）。

秘密素材（registry 密碼等）只存在 Secrets Manager；本路由最多回傳
secret_ref（ARN／名稱），絕不含明文。
"""
from __future__ import annotations

from pydantic import BaseModel

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth import CurrentPrincipal
from app.config import settings
from app.db import get_db
from app.models import App, AuditLog, BuildJob, Registry, Subdomain, Tenant
from app.services import usage as usage_svc
from app.services.retention import tenant_audit_logs

router = APIRouter(tags=["account"])


# ---------- response schemas ----------
class CleanupTask(BaseModel):
    resource: str    # namespace | ecr | secrets | dns | cognito | database
    action: str
    detail: str


class AccountDeletionOut(BaseModel):
    tenant_id: str
    namespace: str
    ecr_prefix: str
    secrets: list[str]        # secret_ref 列表，不含明文
    dns: list[str]            # 該租戶名下的 subdomain FQDN
    tasks: list[CleanupTask]
    deleted: bool = False     # 本端點不真刪，永遠 False


class ExportOut(BaseModel):
    tenant: dict
    apps: list[dict]
    settings: dict
    audit_logs: list[dict] = []  # 2.24／2.23：租戶自身稽核紀錄（account-deletion.md §3.1 audit.json）
    usage: dict = {}  # 2.24（UA8）：用量與費用摘要（account-deletion.md §3.1；usage_records 彙總）
    builds: list[dict] = []  # 2.24（UA8）：映像清單——Git 建置 job 與 digest（account-deletion.md §3.1）


def _get_tenant(principal, db: Session) -> Tenant:
    tenant = db.query(Tenant).filter(Tenant.cognito_sub == principal.sub).one_or_none()
    if tenant is None:
        raise HTTPException(status_code=404, detail="租戶尚未建立")
    return tenant


def _ecr_prefix(tenant: Tenant) -> str:
    """該租戶在 ECR 的倉庫前綴（與 k8s namespace 同名，便於對帳）。"""
    return tenant.namespace


# ---------- GET /v1/export ----------
@router.get("/v1/export", response_model=ExportOut)
def export_my_data(
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
):
    """匯出租戶自己的 apps 與 settings（不含任何秘密素材）。"""
    tenant = _get_tenant(principal, db)

    apps = [
        {
            "id": a.id,
            "name": a.name,
            "image": a.image,
            "os": a.os.value,
            "mode": a.mode.value,
            "status": a.status.value,
            "run_options": a.run_options or {},
            "replicas": a.replicas,
            "cpu_millicores": a.cpu_millicores,
            "memory_mb": a.memory_mb,
            "persistent": a.persistent,
            "subdomain": a.subdomain,
            "created_at": a.created_at,
        }
        for a in (
            db.query(App)
            .filter(App.tenant_id == tenant.id, App.deleted_at.is_(None))
            .order_by(App.created_at)
            .all()
        )
    ]

    audit_logs = tenant_audit_logs(db, tenant.id, limit=500)

    # UA8（2.24）：用量與費用摘要＋映像清單（account-deletion.md §3.1；
    # 秘密素材仍不含——builds 只回 digest 與中繼資料）
    usage_summary = usage_svc.summarize_tenant(db, tenant)
    builds = [
        {
            "id": b.id,
            "repo_url": b.repo_url,
            "repo_ref": b.repo_ref,
            "image_name": b.image_name,
            "status": b.status.value,
            "image_digest": b.image_digest,
            "error_message": b.error_message,
            "created_at": b.created_at,
            "finished_at": b.finished_at,
        }
        for b in db.query(BuildJob).filter(BuildJob.tenant_id == tenant.id).order_by(BuildJob.created_at).all()
    ]

    return ExportOut(
        tenant={
            "id": tenant.id,
            "username": tenant.username,
            "namespace": tenant.namespace,
            "trust_level": tenant.trust_level.value,
            "created_at": tenant.created_at,
        },
        apps=apps,
        settings={
            "quota_apps": tenant.quota_apps,
            "quota_cpu": tenant.quota_cpu,
            "quota_memory_mb": tenant.quota_memory_mb,
            "subdomain_base_domain": settings.subdomain_base_domain,
            "ecr_prefix": _ecr_prefix(tenant),
        },
        audit_logs=audit_logs,
        usage=usage_summary,
        builds=builds,
    )


# ---------- GET /v1/tenants/me/audit-logs（2.23 §3.6.1） ----------
@router.get("/v1/tenants/me/audit-logs")
def my_audit_logs(
    principal: CurrentPrincipal,
    limit: int = 100,
    db: Session = Depends(get_db),
):
    """租戶查詢自身範圍之稽核紀錄（不含平台內部條目；上限 1000）。"""
    tenant = _get_tenant(principal, db)
    logs = tenant_audit_logs(db, tenant.id, limit=min(limit, 1000))
    return {"tenant_id": tenant.id, "count": len(logs), "logs": logs}


# ---------- DELETE /v1/tenants/me ----------
@router.delete("/v1/tenants/me", response_model=AccountDeletionOut)
def request_account_deletion(
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
):
    """帳號刪除申請：回傳清理 task list，不真刪。

    实际资源清理（k8s namespace、ECR、Secrets Manager、DNS、Cognito）
    由部署層的非同步 worker 依 tasks 執行；API 層只負責盤點與記錄。
    """
    tenant = _get_tenant(principal, db)

    secrets = [
        r.secret_ref
        for r in db.query(Registry).filter(Registry.tenant_id == tenant.id).all()
    ]
    dns = [
        s.fqdn
        for s in db.query(Subdomain)
        .filter(Subdomain.tenant_id == tenant.id)
        .all()
    ]
    ecr_prefix = _ecr_prefix(tenant)

    tasks = [
        CleanupTask(
            resource="namespace",
            action="delete_namespace",
            detail=f"刪除 k8s namespace {tenant.namespace}（含所有 workload/PVC）",
        ),
        CleanupTask(
            resource="ecr",
            action="delete_ecr_prefix",
            detail=f"刪除 ECR 前綴 {ecr_prefix} 下的所有倉庫與鏡像",
        ),
        CleanupTask(
            resource="secrets",
            action="delete_secrets",
            detail=f"刪除 Secrets Manager 中 {len(secrets)} 筆租戶憑據引用",
        ),
        CleanupTask(
            resource="dns",
            action="remove_dns_records",
            detail=f"移除 {len(dns)} 筆 subdomain DNS 記錄",
        ),
        CleanupTask(
            resource="cognito",
            action="disable_cognito_user",
            detail=f"停用 Cognito 使用者 sub={principal.sub}",
        ),
        CleanupTask(
            resource="database",
            action="purge_tenant_rows",
            detail=f"清理 database 中 tenant_id={tenant.id} 的关联数据",
        ),
    ]

    db.add(
        AuditLog(
            tenant_id=tenant.id,
            actor=principal.sub,
            action="account.delete_requested",
            target=tenant.namespace,
            detail={"tasks": len(tasks), "dry_run": True},
        )
    )
    db.commit()

    return AccountDeletionOut(
        tenant_id=tenant.id,
        namespace=tenant.namespace,
        ecr_prefix=ecr_prefix,
        secrets=secrets,
        dns=dns,
        tasks=tasks,
        deleted=False,
    )
