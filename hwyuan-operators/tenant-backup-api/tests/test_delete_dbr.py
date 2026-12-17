"""DeleteBackupRequest 删除路径回归测试（WORKPKG-JQ 真 E2E 缺陷修正）。

实测背景：直接 delete Backup CR 不会删物件 storage 资料，Velero backup-sync
controller 会在 ~60s 内把 backup「复活」sync 回 cluster（真cluster、Velero
v1.18.2 實測）。修正：delete_backup 改走官方 DeleteBackupRequest 路径。
"""

from __future__ import annotations

import pytest

from tenant_backup_api.cr_builder import build_delete_backup_request
from tenant_backup_api.models import TenantContext
from tenant_backup_api.service import BackupService, FakeAuditSink, FakeKubeClient, NotFoundError

CTX = TenantContext(tenant_id="jqe2e", actor="tester", namespace="t-jq-e2e")


def test_build_delete_backup_request_shape():
    dbr = build_delete_backup_request("tb-jqe2e-202612160934-001")
    assert dbr["apiVersion"] == "velero.io/v1"
    assert dbr["kind"] == "DeleteBackupRequest"
    assert dbr["metadata"]["name"] == "dbr-tb-jqe2e-202612160934-001"
    assert dbr["metadata"]["namespace"] == "velero"
    assert dbr["spec"] == {"backupName": "tb-jqe2e-202612160934-001"}


def test_build_delete_backup_request_validates_name():
    with pytest.raises(Exception):
        build_delete_backup_request("Bad Name!")


def test_delete_backup_uses_dbr_and_removes_backup():
    fake = FakeKubeClient()
    svc = BackupService(client=fake, audit=FakeAuditSink())
    from tenant_backup_api.cr_builder import build_backup_cr

    fake.create(build_backup_cr(name="tb-x-001", tenant_id="x", namespace="t-x"))
    ctx = TenantContext(tenant_id="x", actor="t", namespace="t-x")
    svc.delete_backup(ctx, "tb-x-001")
    # fake 模拟 Velero：DBR 建立后备份被移除
    assert fake.get("Backup", "velero", "tb-x-001") is None
    assert fake.delete_calls == 1
    assert svc.audit.events[-1]["action"] == "backup.delete"
    assert svc.audit.events[-1]["detail"]["mode"] == "DeleteBackupRequest"


def test_delete_backup_missing_raises():
    svc = BackupService(client=FakeKubeClient(), audit=FakeAuditSink())
    with pytest.raises(NotFoundError):
        svc.delete_backup(CTX, "tb-nope-001")


def test_real_kube_plural_mapping_includes_dbr():
    pytest.importorskip("kubernetes")
    from tenant_backup_api.real_kube import PLURAL_BY_KIND

    assert PLURAL_BY_KIND["DeleteBackupRequest"] == "deletebackuprequests"