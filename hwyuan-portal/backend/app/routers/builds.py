"""Git repo build endpoints (task 2.7).

Endpoints:
- POST   /v1/builds            register a public GitHub repo + enqueue
- GET    /v1/builds            list jobs（QD3：最新在前，created_at desc／id desc）
- GET    /v1/builds/{id}       read one job
- POST   /v1/builds/{id}:cancel  cancel a queued job

Execution is delegated to an injectable runner (services.builds); the
portal itself never clones or builds (offline environment).
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth import CurrentPrincipal
from app.db import get_db
from app.models import AuditLog, BuildJob, BuildStatus, Tenant
from app.schemas import BuildCreate, BuildOut
from app.services import builds as build_svc
from app.services import image_mirror

router = APIRouter(prefix="/v1/builds", tags=["builds"])


def _build_out(job: BuildJob, tenant: Tenant) -> BuildOut:
    """BuildOut＋工作包 CU1 的 ``image_uri``（成功且已锁定 digest 时）。

    ``<ECR registry>/tenants/<tenant.namespace>/<image_name>@<digest>`` ——
    前端「以此映像部署」入口直接用此值带进 /deploy?image=…，部署时 digest
    已钉选（与集群 VAP ``tenant-image-source`` 准入形一致）。
    """
    out = BuildOut.model_validate(job)
    if job.status == BuildStatus.SUCCEEDED and job.image_digest:
        registry = image_mirror.ecr_host()
        out.image_uri = (
            f"{registry}/tenants/{tenant.namespace}/{job.image_name}"
            f"@{job.image_digest}"
        )
    return out


def _get_tenant_for(principal, db: Session) -> Tenant:
    tenant = (
        db.query(Tenant).filter(Tenant.cognito_sub == principal.sub).one_or_none()
    )
    if tenant is None:
        raise HTTPException(status_code=404, detail="租戶尚未建立")
    return tenant


def _get_job(db: Session, tenant: Tenant, job_id: str) -> BuildJob:
    job = (
        db.query(BuildJob)
        .filter(BuildJob.id == job_id, BuildJob.tenant_id == tenant.id)
        .one_or_none()
    )
    if job is None:
        raise HTTPException(status_code=404, detail="建置任務不存在")
    return job


@router.post("", response_model=BuildOut, status_code=201)
def create_build(
    body: BuildCreate,
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
):
    tenant = _get_tenant_for(principal, db)
    try:
        job = build_svc.register_build(
            db,
            tenant_id=tenant.id,
            repo_url=body.repo_url,
            repo_ref=body.repo_ref,
            context=body.context,
            dockerfile=body.dockerfile,
            image_name=body.image_name,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.add(
        AuditLog(
            tenant_id=tenant.id,
            actor=principal.sub,
            action="build.register",
            target=job.repo_url,
            detail={"ref": job.repo_ref, "context": job.context},
        )
    )
    db.commit()
    job = build_svc.dispatch_build(db, job)
    return _build_out(job, tenant)


@router.get("", response_model=list[BuildOut])
def list_builds(
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
):
    tenant = _get_tenant_for(principal, db)
    jobs = (
        db.query(BuildJob)
        .filter(BuildJob.tenant_id == tenant.id)
        # QD3（2026-12-18）：建置清單最新在上——created_at desc，
        # 同一時間以 id desc 當 tie-breaker（原本 asc 造成最舊排最上）。
        .order_by(BuildJob.created_at.desc(), BuildJob.id.desc())
        .all()
    )
    return [_build_out(j, tenant) for j in jobs]


@router.get("/{job_id}", response_model=BuildOut)
def get_build(
    job_id: str,
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
):
    tenant = _get_tenant_for(principal, db)
    return _build_out(_get_job(db, tenant, job_id), tenant)


@router.post("/{job_id}:cancel", response_model=BuildOut)
def cancel_build(
    job_id: str,
    principal: CurrentPrincipal,
    db: Session = Depends(get_db),
):
    tenant = _get_tenant_for(principal, db)
    job = _get_job(db, tenant, job_id)
    try:
        job = build_svc.cancel_build(db, job)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    db.add(
        AuditLog(
            tenant_id=tenant.id,
            actor=principal.sub,
            action="build.cancel",
            target=job.id,
        )
    )
    db.commit()
    return _build_out(job, tenant)
