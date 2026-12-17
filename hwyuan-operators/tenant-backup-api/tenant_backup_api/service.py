"""核心服務層：租戶自助備份／還原的業務邏輯（K8s 呼叫经可注入介面隔離）。

離線測試：``FakeKubeClient``（本檔）＋``FakeAuditSink`` 即可跑全流程；
正式實作將 ``KubeClient`` 接 kubernetes python client（ServiceAccount 限
velero ns 的 backups/restores create/get/list/watch＋delete），見 manifests/。
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Protocol

from .cr_builder import (
    TENANT_LABEL,
    build_backup_cr,
    build_delete_backup_request,
    build_restore_cr,
    extract_backup_status,
    extract_restore_status,
    make_backup_name,
    make_restore_name,
)
from .models import (
    ACTIVE_BACKUP_PHASES,
    BackupInfo,
    BackupPhase,
    RestoreInfo,
    RestorePhase,
    TenantContext,
)
from .quota import BackupQuota


class ServiceError(Exception):
    """基類；HTTP 層映射 see app.py。"""


class ValidationError(ServiceError):
    """输入非法（名称、namespace、mapping 等）。"""


class NotFoundError(ServiceError):
    """资源不存在（或不属于该租户——统一 404，不泄露存在性）。"""


class CrossTenantError(ServiceError):
    """请求的资源属于其他租户（403；与 NotFoundError 区隔供稽核）。"""


class QuotaExceededError(ServiceError):
    """超出配額。"""


class KubeClient(Protocol):
    """最小 K8s 存取介面（velero ns 内的 Backup/Restore CR）。"""

    def create(self, body: dict) -> dict: ...
    def get(self, kind: str, namespace: str, name: str) -> dict | None: ...
    def list(self, kind: str, namespace: str, label_selector: dict | None = None) -> list[dict]: ...
    def delete(self, kind: str, namespace: str, name: str) -> None: ...


class AuditSink(Protocol):
    def emit(self, *, tenant_id: str, actor: str, action: str, target: str, detail: dict) -> None: ...


class FakeKubeClient:
    """内存 fake：测试与骨架演示用；行为对齐 Velero CR（phase 初始 New）。"""

    def __init__(self) -> None:
        self.store: dict[tuple[str, str, str], dict] = {}  # (kind, ns, name) -> cr
        self.create_calls = 0
        self.delete_calls = 0

    def create(self, body: dict) -> dict:
        kind = body["kind"]
        ns = body["metadata"]["namespace"]
        name = body["metadata"]["name"]
        if kind == "DeleteBackupRequest":
            # 模拟 Velero：DBR 会删除 storage 资料并移除对应 Backup CR
            # （真实环境为异步；fake 同步模拟，供离线测试断言 404）。
            target = (body.get("spec") or {}).get("backupName")
            if target:
                self.store.pop(("Backup", ns, target), None)
                self.delete_calls += 1
            return {
                "apiVersion": body["apiVersion"],
                "kind": kind,
                "metadata": dict(body["metadata"]),
                "spec": dict(body.get("spec", {})),
                "status": {"phase": "New"},
            }
        key = (kind, ns, name)
        if key in self.store:
            raise ValueError(f"{kind}/{ns}/{name} 已存在")
        cr = {
            "apiVersion": body["apiVersion"],
            "kind": kind,
            "metadata": dict(body["metadata"]),
            "spec": dict(body.get("spec", {})),
            "status": {
                "phase": "New",
                "progress": {"totalItems": 0, "errors": 0, "warnings": 0},
            },
        }
        self.store[key] = cr
        self.create_calls += 1
        return cr

    def get(self, kind: str, namespace: str, name: str) -> dict | None:
        return self.store.get((kind, namespace, name))

    def list(self, kind: str, namespace: str, label_selector: dict | None = None) -> list[dict]:
        out = [cr for (k, ns, _), cr in self.store.items() if k == kind and ns == namespace]
        if label_selector:
            out = [
                cr
                for cr in out
                if all((cr["metadata"].get("labels") or {}).get(k) == v for k, v in label_selector.items())
            ]
        return out

    def delete(self, kind: str, namespace: str, name: str) -> None:
        self.store.pop((kind, namespace, name), None)
        self.delete_calls += 1

    def set_phase(self, kind: str, namespace: str, name: str, phase: str) -> None:
        """测试辅助：模拟 Velero 推进 phase。"""
        cr = self.store.get((kind, namespace, name))
        if cr:
            cr["status"]["phase"] = phase


class FakeAuditSink:
    def __init__(self) -> None:
        self.events: list[dict] = []

    def emit(self, *, tenant_id: str, actor: str, action: str, target: str, detail: dict) -> None:
        self.events.append(
            {
                "tenant_id": tenant_id,
                "actor": actor,
                "action": action,
                "target": target,
                "detail": detail,
                "at": datetime.now(timezone.utc).isoformat(),
            }
        )


def _tenant_of(cr: dict) -> str | None:
    return (cr.get("metadata", {}).get("labels") or {}).get(TENANT_LABEL)


def _phase(enum_cls, value: str):
    """phase 投影安全版：未知值（Velero 升级新 phase 名）映射 UNKNOWN，不抛错。"""
    try:
        return enum_cls(value)
    except ValueError:
        return enum_cls.UNKNOWN


def _ts(value: Any) -> str | None:
    """真实 K8s API 回传 datetime；fake／kubectl 路径为 str 或 None。统一投影成 ISO str。"""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _assert_owned(cr: dict, tenant_id: str, kind: str, name: str) -> None:
    owner = _tenant_of(cr)
    if owner is None or owner != tenant_id:
        # 不区分「不存在」与「他人资源」对外细节：service 层统一抛 CrossTenantError，
        # HTTP 层映射 403；稽核可区分。
        raise CrossTenantError(f"{kind}/{name} 不属于租户 {tenant_id}")


class BackupService:
    """租戶自助備份服務。所有公開方法第一參數皆為 ``TenantContext``（已認證租戶）。"""

    def __init__(
        self,
        client: KubeClient,
        audit: AuditSink | None = None,
        quota: BackupQuota | None = None,
        velero_namespace: str = "velero",
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self.client = client
        self.audit = audit or FakeAuditSink()
        self.quota = quota or BackupQuota()
        self.velero_ns = velero_namespace
        self._now = now or (lambda: datetime.now(timezone.utc))
        self._seq = 0

    # ---------- Backup ----------

    def create_backup(
        self,
        ctx: TenantContext,
        *,
        snapshot_volumes: bool = False,
        default_volumes_to_fs_backup: bool = True,
    ) -> BackupInfo:
        existing = self._list_tenant_backups(ctx)
        reason = self.quota.check_backup(existing_backups=existing)
        if reason:
            raise QuotaExceededError(reason)
        self._seq += 1
        name = make_backup_name(ctx.tenant_id, self._seq, self._now())
        cr = build_backup_cr(
            name=name,
            tenant_id=ctx.tenant_id,
            namespace=ctx.namespace,
            ttl=self.quota.backup_ttl,
            snapshot_volumes=snapshot_volumes,
            default_volumes_to_fs_backup=default_volumes_to_fs_backup,
        )
        created = self.client.create(cr)
        self.audit.emit(
            tenant_id=ctx.tenant_id,
            actor=ctx.actor,
            action="backup.create",
            target=name,
            detail={"namespace": ctx.namespace, "ttl": self.quota.backup_ttl},
        )
        return self._to_backup_info(created)

    def list_backups(self, ctx: TenantContext) -> list[BackupInfo]:
        return [self._to_backup_info(cr) for cr in self._list_tenant_backups(ctx)]

    def get_backup(self, ctx: TenantContext, name: str) -> BackupInfo:
        cr = self.client.get("Backup", self.velero_ns, name)
        if cr is None:
            raise NotFoundError(f"Backup {name} 不存在")
        _assert_owned(cr, ctx.tenant_id, "Backup", name)
        return self._to_backup_info(cr)

    def delete_backup(self, ctx: TenantContext, name: str) -> None:
        cr = self.client.get("Backup", self.velero_ns, name)
        if cr is None:
            raise NotFoundError(f"Backup {name} 不存在")
        _assert_owned(cr, ctx.tenant_id, "Backup", name)
        phase = _phase(BackupPhase, (cr.get("status") or {}).get("phase", "Unknown"))
        # WORKPKG-JQ 真 E2E 缺陷修正：直接 delete Backup CR 不会删物件 storage
        # 资料，Velero backup-sync controller 之后会把 backup「复活」sync 回来
        # （真cluster实测，Velero v1.18.2）。官方删除路径是 DeleteBackupRequest：
        # Velero 先删 storage 资料、再删 Backup CR（异步，进行中的 backup 亦适用）。
        self.client.create(build_delete_backup_request(name))
        self.audit.emit(
            tenant_id=ctx.tenant_id,
            actor=ctx.actor,
            action="backup.delete",
            target=name,
            detail={"phase_at_delete": phase.value, "mode": "DeleteBackupRequest"},
        )

    # ---------- Restore ----------

    def create_restore(
        self,
        ctx: TenantContext,
        *,
        backup_name: str,
        namespace_mapping: dict[str, str] | None = None,
        include_volumes: bool = True,
    ) -> RestoreInfo:
        src = self.client.get("Backup", self.velero_ns, backup_name)
        if src is None:
            raise NotFoundError(f"Backup {backup_name} 不存在")
        _assert_owned(src, ctx.tenant_id, "Backup", backup_name)
        phase = _phase(BackupPhase, (src.get("status") or {}).get("phase", "Unknown"))
        if phase not in {BackupPhase.COMPLETED, BackupPhase.PARTIALLY_FAILED}:
            raise ValidationError(f"Backup {backup_name} 尚未完成（phase={phase.value}），无法还原")
        if namespace_mapping:
            # 映射来源必须是该租戶自己的 namespace（防止借还原触碰其他 ns）。
            for src_ns in namespace_mapping:
                if src_ns != ctx.namespace:
                    raise ValidationError(
                        f"namespace mapping 来源 {src_ns} 非本租戶 namespace（{ctx.namespace}）"
                    )
        existing_restores = self.client.list(
            "Restore", self.velero_ns, label_selector={TENANT_LABEL: ctx.tenant_id}
        )
        reason = self.quota.check_restore(existing_restores=existing_restores)
        if reason:
            raise QuotaExceededError(reason)
        self._seq += 1
        name = make_restore_name(backup_name, self._seq)
        cr = build_restore_cr(
            name=name,
            tenant_id=ctx.tenant_id,
            namespace=ctx.namespace,
            backup_name=backup_name,
            namespace_mapping=namespace_mapping,
            include_volumes=include_volumes,
        )
        created = self.client.create(cr)
        self.audit.emit(
            tenant_id=ctx.tenant_id,
            actor=ctx.actor,
            action="restore.create",
            target=name,
            detail={
                "from_backup": backup_name,
                "namespace_mapping": namespace_mapping or {},
                "include_volumes": include_volumes,
            },
        )
        return self._to_restore_info(created)

    def list_restores(self, ctx: TenantContext) -> list[RestoreInfo]:
        crs = self.client.list("Restore", self.velero_ns, label_selector={TENANT_LABEL: ctx.tenant_id})
        return [self._to_restore_info(cr) for cr in crs]

    def get_restore(self, ctx: TenantContext, name: str) -> RestoreInfo:
        cr = self.client.get("Restore", self.velero_ns, name)
        if cr is None:
            raise NotFoundError(f"Restore {name} 不存在")
        _assert_owned(cr, ctx.tenant_id, "Restore", name)
        return self._to_restore_info(cr)

    # ---------- 投影 ----------

    def _list_tenant_backups(self, ctx: TenantContext) -> list[dict]:
        return self.client.list("Backup", self.velero_ns, label_selector={TENANT_LABEL: ctx.tenant_id})

    def _to_backup_info(self, cr: dict) -> BackupInfo:
        st = extract_backup_status(cr)
        return BackupInfo(
            name=cr["metadata"]["name"],
            tenant_id=_tenant_of(cr) or "",
            namespace=(cr["metadata"].get("annotations") or {}).get("hwyuan.uk/tenant-namespace", ""),
            phase=_phase(BackupPhase, st["phase"]),
            created_at=_ts(cr["metadata"].get("creationTimestamp")),
            completion_timestamp=_ts(st["completionTimestamp"]),
            expiration=_ts(st["expiration"]),
            total_items=st["totalItems"],
            errors=st["errors"],
            warnings=st["warnings"],
            raw=cr,
        )

    def _to_restore_info(self, cr: dict) -> RestoreInfo:
        st = extract_restore_status(cr)
        return RestoreInfo(
            name=cr["metadata"]["name"],
            tenant_id=_tenant_of(cr) or "",
            namespace=(cr["metadata"].get("annotations") or {}).get("hwyuan.uk/tenant-namespace", ""),
            phase=_phase(RestorePhase, st["phase"]),
            backup_name=st["backupName"],
            created_at=_ts(cr["metadata"].get("creationTimestamp")),
            errors=st["errors"],
            raw=cr,
        )
