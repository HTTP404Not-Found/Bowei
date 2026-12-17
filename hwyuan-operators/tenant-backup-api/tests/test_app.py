"""HTTP 层测试（FastAPI TestClient＋fake resolver／client）：路由、认证、隔离、错误映射。"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tenant_backup_api.app import create_app
from tenant_backup_api.auth import FakeTenantResolver
from tenant_backup_api.download import FakePresignIssuer
from tenant_backup_api.service import BackupService, FakeAuditSink, FakeKubeClient

TID_A = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
TID_B = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
NS_A = "t-alice"
NS_B = "t-bob"
HDR_A = {"Authorization": f"Bearer {TID_A}"}
HDR_B = {"Authorization": f"Bearer {TID_B}"}


@pytest.fixture()
def client():
    kube = FakeKubeClient()
    svc = BackupService(client=kube, audit=FakeAuditSink())
    resolver = FakeTenantResolver(namespaces={TID_A: NS_A, TID_B: NS_B})
    issuer = FakePresignIssuer()
    app = create_app(
        svc,
        resolver,
        s3_bucket="hwyuan-velero-175827184138",
        key_lister=lambda name: [f"backups/{name}/part-0.tgz"],
    )
    app.state.presign_issuer = issuer
    return TestClient(app)


def test_healthz(client):
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.json()["component"] == "tenant-backup-api"


def test_missing_auth_401(client):
    r = client.post(f"/v1/tenants/{TID_A}/backups", json={})
    assert r.status_code == 401


def test_path_tenant_mismatch_401(client):
    r = client.post(f"/v1/tenants/{TID_B}/backups", json={}, headers=HDR_A)
    assert r.status_code == 401


def test_unknown_tenant_401(client):
    r = client.post("/v1/tenants/cccc/backups", json={}, headers={"Authorization": "Bearer cccc"})
    assert r.status_code == 401


def test_create_and_list_and_get(client):
    r = client.post(f"/v1/tenants/{TID_A}/backups", json={}, headers=HDR_A)
    assert r.status_code == 201
    body = r.json()
    assert body["phase"] == "New"
    assert body["tenant_id"] == TID_A
    assert body["namespace"] == NS_A
    name = body["name"]

    r = client.get(f"/v1/tenants/{TID_A}/backups", headers=HDR_A)
    assert r.status_code == 200
    assert [b["name"] for b in r.json()] == [name]

    r = client.get(f"/v1/tenants/{TID_A}/backups/{name}", headers=HDR_A)
    assert r.status_code == 200

    # 租戶 B 看不到／拿不到 A 的备份
    r = client.get(f"/v1/tenants/{TID_B}/backups", headers=HDR_B)
    assert r.json() == []
    r = client.get(f"/v1/tenants/{TID_B}/backups/{name}", headers=HDR_B)
    assert r.status_code == 403


def test_delete_backup(client):
    r = client.post(f"/v1/tenants/{TID_A}/backups", json={}, headers=HDR_A)
    name = r.json()["name"]
    r = client.delete(f"/v1/tenants/{TID_A}/backups/{name}", headers=HDR_A)
    assert r.status_code == 204
    r = client.get(f"/v1/tenants/{TID_A}/backups/{name}", headers=HDR_A)
    assert r.status_code == 404


def test_download_without_config_501():
    from tenant_backup_api.app import create_app as ca

    svc = BackupService(client=FakeKubeClient(), audit=FakeAuditSink())
    app = ca(svc, FakeTenantResolver(namespaces={TID_A: NS_A}))  # 无 bucket／key_lister
    c = TestClient(app)
    r = c.post(f"/v1/tenants/{TID_A}/backups", json={}, headers=HDR_A)
    name = r.json()["name"]
    r = c.post(f"/v1/tenants/{TID_A}/backups/{name}:download", headers=HDR_A)
    assert r.status_code == 501


def test_download_presigned_urls(client):
    r = client.post(f"/v1/tenants/{TID_A}/backups", json={}, headers=HDR_A)
    name = r.json()["name"]
    r = client.post(f"/v1/tenants/{TID_A}/backups/{name}:download", headers=HDR_A)
    assert r.status_code == 200
    body = r.json()
    assert body["backup_name"] == name
    assert len(body["urls"]) == 1
    assert "hwyuan-velero-175827184138" in body["urls"][0]["url"]
    # 下載事件已稽核
    svc_audit = client.app.state.service.audit
    assert any(e["action"] == "backup.download" for e in svc_audit.events)


def test_restore_flow_and_quota(client):
    # 先建备份并置为 Completed（模拟 Velero 完成）
    r = client.post(f"/v1/tenants/{TID_A}/backups", json={}, headers=HDR_A)
    name = r.json()["name"]
    client.app.state.service.client.set_phase("Backup", "velero", name, "Completed")

    r = client.post(
        f"/v1/tenants/{TID_A}/restores",
        json={"backup_name": name, "namespace_mapping": {NS_A: "t-alice-restored"}},
        headers=HDR_A,
    )
    assert r.status_code == 201
    assert r.json()["backup_name"] == name

    # 并发还原配额=1：再建一个被拒（429）
    r = client.post(f"/v1/tenants/{TID_A}/restores", json={"backup_name": name}, headers=HDR_A)
    assert r.status_code == 429

    # 未完成备份不可还原（400）
    r2 = client.post(f"/v1/tenants/{TID_A}/backups", json={}, headers=HDR_A)
    name2 = r2.json()["name"]
    r = client.post(f"/v1/tenants/{TID_A}/restores", json={"backup_name": name2}, headers=HDR_A)
    assert r.status_code == 400


def test_restore_list_and_get(client):
    r = client.post(f"/v1/tenants/{TID_A}/backups", json={}, headers=HDR_A)
    name = r.json()["name"]
    client.app.state.service.client.set_phase("Backup", "velero", name, "Completed")
    r = client.post(f"/v1/tenants/{TID_A}/restores", json={"backup_name": name}, headers=HDR_A)
    rname = r.json()["name"]
    r = client.get(f"/v1/tenants/{TID_A}/restores", headers=HDR_A)
    assert [x["name"] for x in r.json()] == [rname]
    r = client.get(f"/v1/tenants/{TID_A}/restores/{rname}", headers=HDR_A)
    assert r.status_code == 200
    r = client.get(f"/v1/tenants/{TID_B}/restores/{rname}", headers=HDR_B)
    assert r.status_code == 403
