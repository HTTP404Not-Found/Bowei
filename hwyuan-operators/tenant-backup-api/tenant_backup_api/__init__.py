"""tenant-backup-api（任務 2.1a）：租戶自助備份 API 骨架。

設計依據：`docs/phase2/2.1a-tenant-self-backup.md`、
`docs/evaluations/tenant-self-backup.md`（WORKPKG-W 評估）、
`docs/WORKPKG-BS.md`（Velero 實裝實測）。

本元件**不寫 backend**（hwyuan-portal/backend 由其他工作包修改中）；
以獨立 FastAPI 服務形式交付，portal 前端可直連或經 portal-api 轉發（設計見 §7）。

核心原則：
- 所有 Kubernetes 呼叫經可注入的 ``KubeClient`` 介面隔離（測試用 fake，離線可跑）。
- 租戶隔離在應用層強制：backup/restore 名稱與 label 均绑定租戶，
  跨租戶存取一律拒绝（404/403）。
- 所有操作寫稽核事件（可注入 ``AuditSink``）。
- 不含金鑰；AWS/S3 下載採可注入 hook（presigned URL）。
"""

from .models import (  # noqa: F401
    BackupInfo,
    BackupPhase,
    RestoreInfo,
    RestorePhase,
    TenantContext,
)
from .service import (  # noqa: F401
    BackupService,
    CrossTenantError,
    NotFoundError,
    QuotaExceededError,
    ValidationError,
)

__all__ = [
    "BackupInfo",
    "BackupPhase",
    "RestoreInfo",
    "RestorePhase",
    "TenantContext",
    "BackupService",
    "CrossTenantError",
    "NotFoundError",
    "QuotaExceededError",
    "ValidationError",
]
