"""service 层测试：全流程（fake KubeClient＋fake audit），含跨租戶隔离与配額。"""

from __future__ import annotations

import pytest

from tenant_backup_api.models import TenantContext
from tenant_backup_api.quota import BackupQuota
from tenant_backup_api.service import (
    BackupService,
    CrossTenantError,
    FakeAuditSink,
    FakeKubeClient,
    NotFoundError,
    QuotaExceededError,
    ValidationError,
)

TID_A = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
TID_B = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
NS_A = "t-alice"
NS_B = "t-bob"
CTX_A = TenantContext(tenant_id=TID_A, namespace=NS_A, actor="sub-alice")
CTX_B = TenantContext(tenant_id=TID_B, namespace=NS_B, actor="sub-bob")


@pytest.fixture()
def svc():
    return BackupService(client=FakeKubeClient(), audit=FakeAuditSink(), quota=BackupQuota())


def _complete_backup(svc: BackupService, ctx=CTX_A):
    info = svc.create_backup(ctx)
    svc.client.set_phase("Backup", "velero", info.name, "Completed")
    return info


def test_create_backup_creates_cr_and_audit(svc):
    info = svc.create_backup(CTX_A)
    assert info.name.startswith("tb-aaaaaaaa")
    assert info.phase.value == "New"
    cr = svc.client.get("Backup", "velero", info.name)
    assert cr["spec"]["includedNamespaces"] == [NS_A]
    assert cr["metadata"]["labels"]["hwyuan.uk/tenant"] == TID_A
    events = svc.audit.events
    assert len(events) == 1
    assert events[0]["action"] == "backup.create"
    assert events[0]["tenant_id"] == TID_A


def test_list_backups_scoped_to_tenant(svc):
    svc.create_backup(CTX_A)
    svc.create_backup(CTX_B)
    assert len(svc.list_backups(CTX_A)) == 1
    assert len(svc.list_backups(CTX_B)) == 1
    assert svc.list_backups(CTX_A)[0].tenant_id == TID_A


def test_get_backup_cross_tenant_denied(svc):
    info = _complete_backup(svc, CTX_A)
    with pytest.raises(CrossTenantError):
        svc.get_backup(CTX_B, info.name)
    # 自己的可取得
    assert svc.get_backup(CTX_A, info.name).name == info.name


def test_get_backup_not_found(svc):
    with pytest.raises(NotFoundError):
        svc.get_backup(CTX_A, "tb-nope-000000000000-001")


def test_delete_backup_audited(svc):
    info = _complete_backup(svc)
    svc.delete_backup(CTX_A, info.name)
    assert svc.client.get("Backup", "velero", info.name) is None
    assert svc.audit.events[-1]["action"] == "backup.delete"


def test_delete_backup_cross_tenant_denied(svc):
    info = _complete_backup(svc, CTX_A)
    with pytest.raises(CrossTenantError):
        svc.delete_backup(CTX_B, info.name)
    assert svc.client.get("Backup", "velero", info.name) is not None


def test_quota_concurrent_backups(svc):
    # 預设 max_concurrent_backups=2：两个 New 状态即满
    svc.create_backup(CTX_A)
    svc.create_backup(CTX_A)
    with pytest.raises(QuotaExceededError):
        svc.create_backup(CTX_A)
    # 不同租戶互不影响
    svc.create_backup(CTX_B)


def test_quota_total_backups(svc):
    quota = BackupQuota(max_concurrent_backups=5, max_total_backups=2)
    svc2 = BackupService(client=FakeKubeClient(), audit=FakeAuditSink(), quota=quota)
    a = svc2.create_backup(CTX_A)
    svc2.client.set_phase("Backup", "velero", a.name, "Completed")
    b = svc2.create_backup(CTX_A)
    svc2.client.set_phase("Backup", "velero", b.name, "Completed")
    with pytest.raises(QuotaExceededError):
        svc2.create_backup(CTX_A)


def test_create_restore_requires_completed_backup(svc):
    info = svc.create_backup(CTX_A)  # phase=New
    with pytest.raises(ValidationError):
        svc.create_restore(CTX_A, backup_name=info.name)


def test_create_restore_from_completed(svc):
    info = _complete_backup(svc)
    r = svc.create_restore(CTX_A, backup_name=info.name)
    assert r.name.startswith("tr-")
    assert r.backup_name == info.name
    assert r.phase.value == "New"
    cr = svc.client.get("Restore", "velero", r.name)
    assert cr["spec"]["backupName"] == info.name
    assert svc.audit.events[-1]["action"] == "restore.create"


def test_create_restore_rejects_foreign_namespace_mapping(svc):
    info = _complete_backup(svc, CTX_A)
    with pytest.raises(ValidationError):
        svc.create_restore(CTX_A, backup_name=info.name, namespace_mapping={NS_B: "t-bob-x"})
    # 自己的 ns 映射允许
    r = svc.create_restore(CTX_A, backup_name=info.name, namespace_mapping={NS_A: "t-alice-restored"})
    cr = svc.client.get("Restore", "velero", r.name)
    assert cr["spec"]["namespaceMapping"] == {NS_A: {"name": "t-alice-restored"}}


def test_create_restore_cross_tenant_backup_denied(svc):
    info = _complete_backup(svc, CTX_A)
    with pytest.raises(CrossTenantError):
        svc.create_restore(CTX_B, backup_name=info.name)


def test_restore_quota(svc):
    info = _complete_backup(svc)
    svc.create_restore(CTX_A, backup_name=info.name)  # phase=New → 占用并发额
    with pytest.raises(QuotaExceededError):
        svc.create_restore(CTX_A, backup_name=info.name)


def test_list_and_get_restore(svc):
    info = _complete_backup(svc)
    r = svc.create_restore(CTX_A, backup_name=info.name)
    assert [x.name for x in svc.list_restores(CTX_A)] == [r.name]
    assert svc.get_restore(CTX_A, r.name).name == r.name
    with pytest.raises(CrossTenantError):
        svc.get_restore(CTX_B, r.name)
