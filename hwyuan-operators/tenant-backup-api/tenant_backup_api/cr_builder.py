"""Velero Backup／Restore CR 產生器（純函式，無 I/O）。

命名與標籤約定（設計文件 §5）：
- 名稱前綴 ``tb-``（tenant backup）／``tr-``（tenant restore）＋租戶 id 前 8 碼＋時間戳／序號，
  使任何備份一眼可歸戶，且避免租戶間撞名。
- label ``hwyuan.uk/tenant: <tenant_id>``：自助備份的租戶標記（與每日排程的
  ``hwyuan.uk/backup: "true"`` 是不同維度；後者標記「納入每日排程」的租戶 namespace）。
- Backup CR 建立於 ``velero`` namespace（與 `hwyuan-gitops/platform/velero/schedule.yaml` 同 ns）。
- 自助備份以 ``includedNamespaces: [<租戶 ns>]`` 明確限定範圍，
  **不依賴**排程 labelSelector 的語義（該語義【不確定】：namespace 層或資源層）。
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

API_GROUP = "velero.io/v1"
VELERO_NAMESPACE = "velero"
TENANT_LABEL = "hwyuan.uk/tenant"
BACKUP_INCLUDE_LABEL = "hwyuan.uk/backup"
NAME_RE = re.compile(r"^[a-z0-9]([-a-z0-9]*[a-z0-9])?$")  # RFC1123 subdomain
MAX_NAME_LEN = 253
MAX_NS_LEN = 63


class CRBuilderError(Exception):
    """CR 組裝前的輸入驗證錯誤。"""


def validate_name(name: str) -> str:
    if not name or not NAME_RE.match(name) or len(name) > MAX_NAME_LEN:
        raise CRBuilderError(f"非法名稱（需 RFC1123、≤{MAX_NAME_LEN} 字元）：{name!r}")
    return name


def validate_namespace(ns: str) -> str:
    if not ns or not NAME_RE.match(ns) or len(ns) > MAX_NS_LEN:
        raise CRBuilderError(f"非法 namespace：{ns!r}")
    return ns


def make_backup_name(tenant_id: str, seq: int, when: datetime | None = None) -> str:
    """產生租戶自助備份名稱：``tb-<tenant前8>-<yyyymmddhhmm>-<seq>``。"""
    when = when or datetime.now(timezone.utc)
    stamp = when.strftime("%Y%m%d%H%M")
    short = tenant_id[:8].lower()
    return validate_name(f"tb-{short}-{stamp}-{seq:03d}")


def make_restore_name(backup_name: str, seq: int) -> str:
    return validate_name(f"tr-{backup_name.removeprefix('tb-')}-{seq:03d}")


def build_delete_backup_request(backup_name: str, *, name: str | None = None) -> dict:
    """組裝 Velero DeleteBackupRequest CR（WORKPKG-JQ 真 E2E 缺陷修正）。

    真cluster實測（Velero v1.18.2）：直接 delete Backup CR **不會**刪除物件
    storage 內的備份資料；backup-sync controller 隨後會把 storage 中仍存在、
    cluster 中已消失的 backup 重新 sync 回 cluster（「复活」）。官方刪除路徑是
    建立 DeleteBackupRequest：Velero 先删 storage 資料、再删 Backup CR，
    因此不會被 backup-sync 拉回。
    """
    validate_name(backup_name)
    dbr_name = validate_name(name or f"dbr-{backup_name}")
    return {
        "apiVersion": API_GROUP,
        "kind": "DeleteBackupRequest",
        "metadata": {
            "name": dbr_name,
            "namespace": VELERO_NAMESPACE,
            "labels": {"hwyuan.uk/backup-source": "tenant-self-service"},
        },
        "spec": {"backupName": backup_name},
    }


def build_backup_cr(
    *,
    name: str,
    tenant_id: str,
    namespace: str,
    ttl: str = "168h",
    snapshot_volumes: bool = False,
    default_volumes_to_fs_backup: bool = True,
    include_cluster_scoped: bool = False,
) -> dict:
    """組裝 Velero Backup CR（dict，可直接 kubectl apply 或經 client 送 API）。

    - 預設 ``snapshot_volumes=False``＋``defaultVolumesToFsBackup=True``：
      與 WORKPKG-BS 實測路徑一致（Lab 無 EBS CSI snapshot，FSB 走 node-agent restic）。
    - ``include_cluster_scoped=False``：租戶自助備份預設不含 cluster-scoped 資源，
      避免租戶觸發平台級資源備份。
    """
    validate_name(name)
    validate_namespace(namespace)
    spec: dict = {
        "includedNamespaces": [namespace],
        "ttl": ttl,
        "snapshotVolumes": snapshot_volumes,
        "defaultVolumesToFsBackup": default_volumes_to_fs_backup,
        "defaultItemOperationTimeout": "4h",
    }
    if include_cluster_scoped:
        spec["includeClusterScopedResources"] = True
    return {
        "apiVersion": API_GROUP,
        "kind": "Backup",
        "metadata": {
            "name": name,
            "namespace": VELERO_NAMESPACE,
            "labels": {
                TENANT_LABEL: tenant_id,
                "hwyuan.uk/backup-source": "tenant-self-service",
            },
            "annotations": {
                "hwyuan.uk/task": "2.1a",
                "hwyuan.uk/tenant-namespace": namespace,
            },
        },
        "spec": spec,
    }


def build_restore_cr(
    *,
    name: str,
    tenant_id: str,
    namespace: str,
    backup_name: str,
    namespace_mapping: dict[str, str] | None = None,
    include_volumes: bool = True,
) -> dict:
    """組裝 Velero Restore CR。

    - ``namespace_mapping``：可選「還原到新 namespace」（如 ``{"t-a": "t-a-restored"}``），
      避免覆盖现況（WORKPKG-BS §四.2：原 ns 仍在時 nodePort 會撞）。
    - 僅允許映射到**同一租戶**的來源 ns（呼叫端須先驗證 mapping 的 key ∈ {租戶 ns}）。
    """
    validate_name(name)
    validate_name(backup_name)
    validate_namespace(namespace)
    if namespace_mapping:
        for src, dst in namespace_mapping.items():
            validate_namespace(src)
            validate_namespace(dst)
    spec: dict = {
        "backupName": backup_name,
        "includeClusterResources": None,  # 跟隨 backup 設定
    }
    if namespace_mapping:
        spec["namespaceMapping"] = {
            src: {"name": dst} for src, dst in namespace_mapping.items()
        }
    if not include_volumes:
        spec["includeVolumes"] = False
    return {
        "apiVersion": API_GROUP,
        "kind": "Restore",
        "metadata": {
            "name": name,
            "namespace": VELERO_NAMESPACE,
            "labels": {
                TENANT_LABEL: tenant_id,
                "hwyuan.uk/backup-source": "tenant-self-service",
            },
            "annotations": {
                "hwyuan.uk/task": "2.1a",
                "hwyuan.uk/restore-from-backup": backup_name,
            },
        },
        "spec": spec,
    }


def extract_backup_status(cr: dict) -> dict:
    """從 Backup CR 取出 phase 計數（給 service 投影成 BackupInfo）。"""
    status = cr.get("status") or {}
    return {
        "phase": status.get("phase", "Unknown"),
        "completionTimestamp": status.get("completionTimestamp"),
        "expiration": status.get("expiration"),
        "totalItems": (status.get("progress") or {}).get("totalItems", 0),
        "errors": (status.get("progress") or {}).get("errors", 0),
        "warnings": (status.get("progress") or {}).get("warnings", 0),
        "validationErrors": (status.get("validationErrors") or 0),
    }


def extract_restore_status(cr: dict) -> dict:
    status = cr.get("status") or {}
    return {
        "phase": status.get("phase", "Unknown"),
        "backupName": (cr.get("spec") or {}).get("backupName"),
        "errors": (status.get("errors") or 0),
    }
