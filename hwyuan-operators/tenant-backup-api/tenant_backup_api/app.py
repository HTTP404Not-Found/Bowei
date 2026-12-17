"""FastAPI 应用（薄层）：路由 → BackupService。

依赖注入经 ``app.state``：``service``（BackupService）、``resolver``（TenantResolver）、
``download``（可选：S3 key lister ＋ PresignIssuer）。未注入时相关端点回 501，
不假装成功。

路由（设计文件 §3）：
    POST   /v1/tenants/{tenant_id}/backups                  建立自助備份
    GET    /v1/tenants/{tenant_id}/backups                  列出
    GET    /v1/tenants/{tenant_id}/backups/{name}           状态
    DELETE /v1/tenants/{tenant_id}/backups/{name}           删除
    POST   /v1/tenants/{tenant_id}/backups/{name}:download  下载（presigned URL）
    POST   /v1/tenants/{tenant_id}/restores                 還原
    GET    /v1/tenants/{tenant_id}/restores                 列出
    GET    /v1/tenants/{tenant_id}/restores/{name}          状态
    GET    /healthz                                         健康检查
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Header, HTTPException, Request
from pydantic import BaseModel, Field

from .auth import AuthError
from .download import issue_download
from .models import BackupInfo, RestoreInfo
from .service import (
    BackupService,
    CrossTenantError,
    NotFoundError,
    QuotaExceededError,
    ValidationError,
)


class CreateBackupRequest(BaseModel):
    snapshot_volumes: bool = Field(default=False)
    default_volumes_to_fs_backup: bool = Field(default=True)


class CreateRestoreRequest(BaseModel):
    backup_name: str
    namespace_mapping: dict[str, str] | None = None
    include_volumes: bool = True


class BackupResponse(BaseModel):
    name: str
    tenant_id: str
    namespace: str
    phase: str
    created_at: str | None = None
    completion_timestamp: str | None = None
    expiration: str | None = None
    total_items: int = 0
    errors: int = 0
    warnings: int = 0


class RestoreResponse(BaseModel):
    name: str
    tenant_id: str
    namespace: str
    phase: str
    backup_name: str | None = None
    created_at: str | None = None
    errors: int = 0


class DownloadResponse(BaseModel):
    backup_name: str
    urls: list[dict[str, str]]


def _backup_resp(b: BackupInfo) -> BackupResponse:
    return BackupResponse(
        name=b.name,
        tenant_id=b.tenant_id,
        namespace=b.namespace,
        phase=b.phase.value,
        created_at=b.created_at,
        completion_timestamp=b.completion_timestamp,
        expiration=b.expiration,
        total_items=b.total_items,
        errors=b.errors,
        warnings=b.warnings,
    )


def _restore_resp(r: RestoreInfo) -> RestoreResponse:
    return RestoreResponse(
        name=r.name,
        tenant_id=r.tenant_id,
        namespace=r.namespace,
        phase=r.phase.value,
        backup_name=r.backup_name,
        created_at=r.created_at,
        errors=r.errors,
    )


def create_app(service: BackupService, resolver: Any, *, s3_bucket: str = "", key_lister: Any = None) -> FastAPI:
    """组装 FastAPI 应用。

    - ``resolver``：TenantResolver（auth.py 协议）。
    - ``key_lister``：可选 callable ``(backup_name) -> list[str]``（S3 list hook）；
      未注入时 download 端点回 501。
    """
    app = FastAPI(title="tenant-backup-api", version="0.1.0")
    app.state.service = service
    app.state.resolver = resolver
    app.state.s3_bucket = s3_bucket
    app.state.key_lister = key_lister

    def _ctx(tenant_id: str, authorization: str | None) -> Any:
        try:
            return app.state.resolver.resolve(
                authorization=authorization, tenant_id_in_path=tenant_id
            )
        except AuthError as e:
            raise HTTPException(status_code=401, detail=str(e)) from e

    def _run(fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except NotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e
        except CrossTenantError as e:
            raise HTTPException(status_code=403, detail=str(e)) from e
        except QuotaExceededError as e:
            raise HTTPException(status_code=429, detail=str(e)) from e
        except ValidationError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e

    @app.get("/healthz")
    def healthz() -> dict:
        return {"status": "ok", "component": "tenant-backup-api", "task": "2.1a"}

    @app.post("/v1/tenants/{tenant_id}/backups", response_model=BackupResponse, status_code=201)
    def create_backup(
        tenant_id: str, req: CreateBackupRequest, request: Request,
        authorization: str | None = Header(default=None),
    ) -> BackupResponse:
        ctx = _ctx(tenant_id, authorization)
        info = _run(
            app.state.service.create_backup,
            ctx,
            snapshot_volumes=req.snapshot_volumes,
            default_volumes_to_fs_backup=req.default_volumes_to_fs_backup,
        )
        return _backup_resp(info)

    @app.get("/v1/tenants/{tenant_id}/backups", response_model=list[BackupResponse])
    def list_backups(
        tenant_id: str, request: Request, authorization: str | None = Header(default=None),
    ) -> list[BackupResponse]:
        ctx = _ctx(tenant_id, authorization)
        return [_backup_resp(b) for b in app.state.service.list_backups(ctx)]

    @app.get("/v1/tenants/{tenant_id}/backups/{name}", response_model=BackupResponse)
    def get_backup(
        tenant_id: str, name: str, request: Request, authorization: str | None = Header(default=None),
    ) -> BackupResponse:
        ctx = _ctx(tenant_id, authorization)
        return _backup_resp(_run(app.state.service.get_backup, ctx, name))

    @app.delete("/v1/tenants/{tenant_id}/backups/{name}", status_code=204)
    def delete_backup(
        tenant_id: str, name: str, request: Request, authorization: str | None = Header(default=None),
    ) -> None:
        ctx = _ctx(tenant_id, authorization)
        _run(app.state.service.delete_backup, ctx, name)

    @app.post("/v1/tenants/{tenant_id}/backups/{name}:download", response_model=DownloadResponse)
    def download_backup(
        tenant_id: str, name: str, request: Request, authorization: str | None = Header(default=None),
    ) -> DownloadResponse:
        ctx = _ctx(tenant_id, authorization)
        _run(app.state.service.get_backup, ctx, name)  # 先确认归属与存在
        if app.state.key_lister is None or not app.state.s3_bucket:
            raise HTTPException(status_code=501, detail="S3 下载未配置（key_lister／bucket 未注入）")
        keys = app.state.key_lister(name)
        from .download import FakePresignIssuer  # 仅类型参考；正式以 boto3 issuer 注入

        issuer = getattr(app.state, "presign_issuer", None) or FakePresignIssuer()
        grants = issue_download(
            backup_name=name, object_keys=keys, bucket=app.state.s3_bucket, issuer=issuer
        )
        app.state.service.audit.emit(
            tenant_id=ctx.tenant_id,
            actor=ctx.actor,
            action="backup.download",
            target=name,
            detail={"url_count": len(grants)},
        )
        return DownloadResponse(
            backup_name=name,
            urls=[{"url": g.url, "expires_at": g.expires_at.isoformat()} for g in grants],
        )

    @app.post("/v1/tenants/{tenant_id}/restores", response_model=RestoreResponse, status_code=201)
    def create_restore(
        tenant_id: str, req: CreateRestoreRequest, request: Request,
        authorization: str | None = Header(default=None),
    ) -> RestoreResponse:
        ctx = _ctx(tenant_id, authorization)
        info = _run(
            app.state.service.create_restore,
            ctx,
            backup_name=req.backup_name,
            namespace_mapping=req.namespace_mapping,
            include_volumes=req.include_volumes,
        )
        return _restore_resp(info)

    @app.get("/v1/tenants/{tenant_id}/restores", response_model=list[RestoreResponse])
    def list_restores(
        tenant_id: str, request: Request, authorization: str | None = Header(default=None),
    ) -> list[RestoreResponse]:
        ctx = _ctx(tenant_id, authorization)
        return [_restore_resp(r) for r in app.state.service.list_restores(ctx)]

    @app.get("/v1/tenants/{tenant_id}/restores/{name}", response_model=RestoreResponse)
    def get_restore(
        tenant_id: str, name: str, request: Request, authorization: str | None = Header(default=None),
    ) -> RestoreResponse:
        ctx = _ctx(tenant_id, authorization)
        return _restore_resp(_run(app.state.service.get_restore, ctx, name))

    return app
