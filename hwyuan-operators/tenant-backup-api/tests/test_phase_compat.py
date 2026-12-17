"""phase 相容性回归测试（WORKPKG-JQ，真 E2E 发现的缺陷）。

实测背景：Lab cluster Velero v1.18.2 的执行中 phase 为 ``InProgress``（骨架原
enum 只有 ``Running``），真实 E2E 时 GET backup 回 500（ValueError）。本档锁定：
1. ``InProgress`` 被识别且计入 active（配额语义不变）。
2. 任何未知 phase 值投影为 ``Unknown``，不抛错（Velero 升级不再打挂 API）。
3. ``creationTimestamp`` 为 datetime（真实 kubernetes client 行为）时投影成 ISO str。
"""

from __future__ import annotations

from datetime import datetime, timezone

from tenant_backup_api.models import (
    ACTIVE_BACKUP_PHASES,
    ACTIVE_RESTORE_PHASES,
    BackupPhase,
    RestorePhase,
)
from tenant_backup_api.quota import BackupQuota
from tenant_backup_api.service import _phase, _ts
from tenant_backup_api.cr_builder import build_backup_cr, extract_backup_status


def test_in_progress_is_active_backup_phase():
    assert BackupPhase.IN_PROGRESS in ACTIVE_BACKUP_PHASES
    assert RestorePhase.IN_PROGRESS in ACTIVE_RESTORE_PHASES


def test_unknown_phase_maps_to_unknown_not_raise():
    assert _phase(BackupPhase, "InProgress") is BackupPhase.IN_PROGRESS
    assert _phase(BackupPhase, "SomeFuturePhase") is BackupPhase.UNKNOWN
    assert _phase(RestorePhase, "Whatever") is RestorePhase.UNKNOWN


def test_quota_counts_in_progress_as_active():
    q = BackupQuota(max_concurrent_backups=2)
    existing = [
        {"status": {"phase": "InProgress"}},
        {"status": {"phase": "New"}},
    ]
    assert q.check_backup(existing_backups=existing) == "同時備份數已達上限（2/2）"
    # 未知 phase 不算 active（保守：不阻断建立，但也不计入）
    existing2 = [{"status": {"phase": "FuturePhase"}}]
    assert q.check_backup(existing_backups=existing2) is None


def test_datetime_timestamp_projects_to_iso_str():
    cr = build_backup_cr(name="tb-x-001", tenant_id="x", namespace="t-x")
    cr["metadata"]["creationTimestamp"] = datetime(2026, 12, 16, 9, 34, 25, tzinfo=timezone.utc)
    cr["status"] = {
        "phase": "InProgress",
        "completionTimestamp": None,
        "expiration": datetime(2026, 12, 23, 9, 34, 25, tzinfo=timezone.utc),
    }
    st = extract_backup_status(cr)
    assert _ts(cr["metadata"]["creationTimestamp"]) == "2026-12-16T09:34:25+00:00"
    assert _ts(st["expiration"]).startswith("2026-12-23T09:34:25")
    assert _phase(BackupPhase, st["phase"]) is BackupPhase.IN_PROGRESS
    assert _ts(None) is None
    assert _ts("2026-12-16T09:34:25Z") == "2026-12-16T09:34:25Z"  # fake/kubectl 路径不变