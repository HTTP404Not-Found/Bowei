"""download（presigned URL hook）与 quota 单元测试。"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from tenant_backup_api.download import (
    DEFAULT_TTL_SECONDS,
    FakePresignIssuer,
    issue_download,
)
from tenant_backup_api.quota import BackupQuota


def test_issue_download_prefix_enforced():
    issuer = FakePresignIssuer()
    grants = issue_download(
        backup_name="tb-x-1",
        object_keys=["backups/tb-x-1/part-0.tgz", "backups/tb-x-1/metadata.json"],
        bucket="hwyuan-velero-175827184138",
        issuer=issuer,
    )
    assert len(grants) == 2
    assert all(g.backup_name == "tb-x-1" for g in grants)
    assert all("hwyuan-velero-175827184138" in g.url for g in grants)
    assert issuer.calls[0]["ttl_seconds"] == DEFAULT_TTL_SECONDS
    assert grants[0].expires_at > datetime.now(timezone.utc)


def test_issue_download_rejects_foreign_prefix():
    issuer = FakePresignIssuer()
    with pytest.raises(ValueError):
        issue_download(
            backup_name="tb-x-1",
            object_keys=["backups/tb-OTHER-2/part-0.tgz"],
            bucket="b",
            issuer=issuer,
        )
    assert issuer.calls == []  # 越prefix 鍵不簽發


def test_issue_download_empty():
    grants = issue_download(backup_name="tb-x-1", object_keys=[], bucket="b", issuer=FakePresignIssuer())
    assert grants == []


def _cr(phase: str) -> dict:
    return {"status": {"phase": phase}}


def test_quota_check_backup_concurrent():
    q = BackupQuota(max_concurrent_backups=2, max_total_backups=10)
    existing = [_cr("New"), _cr("Running")]
    assert q.check_backup(existing_backups=existing) is not None
    assert q.check_backup(existing_backups=[_cr("Completed"), _cr("Failed")]) is None


def test_quota_check_backup_total():
    q = BackupQuota(max_concurrent_backups=5, max_total_backups=2)
    existing = [_cr("Completed"), _cr("PartiallyFailed")]
    reason = q.check_backup(existing_backups=existing)
    assert reason is not None and "总數" in reason


def test_quota_check_restore():
    q = BackupQuota(max_concurrent_restores=1)
    assert q.check_restore(existing_restores=[_cr("New")]) is not None
    assert q.check_restore(existing_restores=[_cr("Completed")]) is None
    assert q.check_restore(existing_restores=[]) is None
