"""配額策略（設計文件 §6）：租戶自助備份／還原的數量上限。

全部可注入；預設值為【推定】，正式環境依費用與 Storage 容量調整。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class BackupQuota:
    """单一租戶的備份配額。"""

    max_concurrent_backups: int = 2      # 同時 Running/New 的 Backup 上限
    max_total_backups: int = 10          # 該租戶现存 Backup 总數上限（含未完成）
    max_concurrent_restores: int = 1     # 同時 Running/New 的 Restore 上限
    backup_ttl: str = "168h"             # 與每日排程一致：保留 7 天【推定】

    def check_backup(
        self, *, existing_backups: list[dict], creating: bool = True
    ) -> str | None:
        """回傳拒绝原因；None＝允許。

        ``existing_backups``：該租戶的 Backup CR 列表（已含 status）。
        """
        from .models import ACTIVE_BACKUP_PHASES, BackupPhase
        from .service import _phase as _safe_phase

        active = sum(
            1
            for b in existing_backups
            if _safe_phase(BackupPhase, (b.get("status") or {}).get("phase", "Unknown"))
            in ACTIVE_BACKUP_PHASES
        )
        if creating and active >= self.max_concurrent_backups:
            return f"同時備份數已達上限（{active}/{self.max_concurrent_backups}）"
        if creating and len(existing_backups) >= self.max_total_backups:
            return f"備份总數已達上限（{len(existing_backups)}/{self.max_total_backups}）"
        return None

    def check_restore(self, *, existing_restores: list[dict]) -> str | None:
        from .models import ACTIVE_RESTORE_PHASES, RestorePhase
        from .service import _phase as _safe_phase

        active = sum(
            1
            for r in existing_restores
            if _safe_phase(RestorePhase, (r.get("status") or {}).get("phase", "Unknown"))
            in ACTIVE_RESTORE_PHASES
        )
        if active >= self.max_concurrent_restores:
            return f"同時還原數已達上限（{active}/{self.max_concurrent_restores}）"
        return None
