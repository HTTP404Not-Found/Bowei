"""cr_builder 单元测试：CR 组装、命名、验证、状态投影。"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from tenant_backup_api.cr_builder import (
    CRBuilderError,
    TENANT_LABEL,
    VELERO_NAMESPACE,
    build_backup_cr,
    build_restore_cr,
    extract_backup_status,
    extract_restore_status,
    make_backup_name,
    make_restore_name,
    validate_name,
    validate_namespace,
)

NS = "t-alice"
TID = "a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6"


def test_make_backup_name_format():
    when = datetime(2026, 12, 16, 3, 0, tzinfo=timezone.utc)
    name = make_backup_name(TID, 7, when)
    assert name == "tb-a1b2c3d4-202612160300-007"
    validate_name(name)  # RFC1123 合法


def test_make_restore_name_format():
    assert make_restore_name("tb-a1b2c3d4-202612160300-007", 2) == "tr-a1b2c3d4-202612160300-007-002"


@pytest.mark.parametrize("bad", ["", "UPPER", "a..b", "-lead", "trail-", "x" * 254])
def test_validate_name_rejects(bad):
    with pytest.raises(CRBuilderError):
        validate_name(bad)


def test_validate_namespace_rejects():
    with pytest.raises(CRBuilderError):
        validate_namespace("t_alice")  # 底線非法
    with pytest.raises(CRBuilderError):
        validate_namespace("")


def test_build_backup_cr_shape():
    cr = build_backup_cr(name="tb-x-1", tenant_id=TID, namespace=NS, ttl="24h")
    assert cr["apiVersion"] == "velero.io/v1"
    assert cr["kind"] == "Backup"
    assert cr["metadata"]["namespace"] == VELERO_NAMESPACE
    assert cr["metadata"]["labels"][TENANT_LABEL] == TID
    assert cr["metadata"]["labels"]["hwyuan.uk/backup-source"] == "tenant-self-service"
    assert cr["metadata"]["annotations"]["hwyuan.uk/task"] == "2.1a"
    assert cr["metadata"]["annotations"]["hwyuan.uk/tenant-namespace"] == NS
    # 自助备份显式限定租戶 ns，不依赖排程 labelSelector
    assert cr["spec"]["includedNamespaces"] == [NS]
    assert cr["spec"]["ttl"] == "24h"
    assert cr["spec"]["snapshotVolumes"] is False
    assert cr["spec"]["defaultVolumesToFsBackup"] is True
    assert "includeClusterScopedResources" not in cr["spec"]


def test_build_backup_cr_cluster_scoped_optin():
    cr = build_backup_cr(name="tb-x-2", tenant_id=TID, namespace=NS, include_cluster_scoped=True)
    assert cr["spec"]["includeClusterScopedResources"] is True


def test_build_restore_cr_shape():
    cr = build_restore_cr(
        name="tr-x-1", tenant_id=TID, namespace=NS, backup_name="tb-x-1",
        namespace_mapping={NS: "t-alice-restored"},
    )
    assert cr["kind"] == "Restore"
    assert cr["metadata"]["namespace"] == VELERO_NAMESPACE
    assert cr["metadata"]["labels"][TENANT_LABEL] == TID
    assert cr["spec"]["backupName"] == "tb-x-1"
    assert cr["spec"]["namespaceMapping"] == {NS: {"name": "t-alice-restored"}}
    assert "includeVolumes" not in cr["spec"]  # 默认含 volumes


def test_build_restore_cr_no_volumes():
    cr = build_restore_cr(name="tr-x-2", tenant_id=TID, namespace=NS, backup_name="tb-x-1", include_volumes=False)
    assert cr["spec"]["includeVolumes"] is False


def test_build_backup_cr_rejects_bad_namespace():
    with pytest.raises(CRBuilderError):
        build_backup_cr(name="tb-x-3", tenant_id=TID, namespace="Bad_NS")


def test_extract_backup_status_defaults():
    cr = {"status": {"phase": "Completed", "progress": {"totalItems": 67, "errors": 0, "warnings": 1}}}
    st = extract_backup_status(cr)
    assert st["phase"] == "Completed"
    assert st["totalItems"] == 67
    assert st["warnings"] == 1
    assert st["expiration"] is None


def test_extract_backup_status_empty():
    st = extract_backup_status({})
    assert st["phase"] == "Unknown"
    assert st["totalItems"] == 0


def test_extract_restore_status():
    cr = {"spec": {"backupName": "tb-x-1"}, "status": {"phase": "Running", "errors": 2}}
    st = extract_restore_status(cr)
    assert st["phase"] == "Running"
    assert st["backupName"] == "tb-x-1"
    assert st["errors"] == 2
