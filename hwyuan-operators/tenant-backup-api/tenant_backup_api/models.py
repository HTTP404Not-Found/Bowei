"""資料模型：租戶上下文、備份／還原狀態列舉與資訊物件（純 dataclass，無外部依賴）。"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from typing import Any


class BackupPhase(str, enum.Enum):
    """ Velero Backup CR 的 phase（對照 velero.io/v1 Backup status）。

    注意：Velero v1.18 起执行中 phase 为 ``InProgress``（旧版为 ``Running``）；
    两者都收录，未知值由 service 投影层安全映射为 ``Unknown``。
    """

    NEW = "New"
    IN_PROGRESS = "InProgress"
    RUNNING = "Running"
    COMPLETED = "Completed"
    PARTIALLY_FAILED = "PartiallyFailed"
    FAILED = "Failed"
    CANCELING = "Canceling"
    DELETING = "Deleting"
    UNKNOWN = "Unknown"


class RestorePhase(str, enum.Enum):
    """Velero Restore CR 的 phase（v1.18 执行中为 ``InProgress``）。"""

    NEW = "New"
    IN_PROGRESS = "InProgress"
    RUNNING = "Running"
    COMPLETED = "Completed"
    PARTIALLY_FAILED = "PartiallyFailed"
    FAILED = "Failed"
    UNKNOWN = "Unknown"


ACTIVE_BACKUP_PHASES = {BackupPhase.NEW, BackupPhase.IN_PROGRESS, BackupPhase.RUNNING, BackupPhase.CANCELING}
ACTIVE_RESTORE_PHASES = {RestorePhase.NEW, RestorePhase.IN_PROGRESS, RestorePhase.RUNNING}


@dataclass(frozen=True)
class TenantContext:
    """已認證租戶上下文（由 auth hook 從 JWT 解析；骨架不连 Cognito）。

    - ``tenant_id``：portal ``tenants.id``（32 hex）。
    - ``namespace``：租戶 namespace。注意 repo 內有兩種約定
      （``tenant-<tenant_id>``，見 backend/app/services/k8s_exec.py；
      ``t-*``，見 Argo AppProject `tenants` destinations），
      本骨架不假設前綴，一律由 resolver 給定。【不確定：最終約定】
    """

    tenant_id: str
    namespace: str
    actor: str = "system"  # cognito sub 或 "system"


@dataclass
class BackupInfo:
    """回傳給前端的備份视图（從 Velero Backup CR 投影）。"""

    name: str
    tenant_id: str
    namespace: str
    phase: BackupPhase
    created_at: str | None = None
    completion_timestamp: str | None = None
    expiration: str | None = None
    total_items: int = 0
    errors: int = 0
    warnings: int = 0
    validation_errors: int = 0
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class RestoreInfo:
    """回傳給前端的還原视图（從 Velero Restore CR 投影）。"""

    name: str
    tenant_id: str
    namespace: str
    phase: RestorePhase
    backup_name: str | None = None
    created_at: str | None = None
    errors: int = 0
    raw: dict[str, Any] = field(default_factory=dict)
