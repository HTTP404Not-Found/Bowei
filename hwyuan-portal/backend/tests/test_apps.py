"""App CRUD + subdomain lifecycle through the API (tasks 1.38, 1.39)."""
from app.models import Subdomain, SubdomainStatus

HDRS = {"X-Test-Sub": "test-sub-alice"}


def _create_app(client, name="web", image="nginx:latest"):
    return client.post(
        "/v1/apps",
        json={
            "name": name,
            "image": image,
            "run_options": {"ports": [80], "env": {"K": "V"}},
            "replicas": 1,
            "cpu_millicores": 250,
            "memory_mb": 256,
        },
        headers=HDRS,
    )


def test_create_app_allocates_subdomain(client, tenant):
    resp = _create_app(client)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["subdomain"] == "web-alice.apps.hwyuan.uk"
    assert body["os"] == "linux"
    assert body["mode"] == "service"
    assert body["status"] == "creating"
    assert body["run_options"] == {
        "ports": [80], "env": {"K": "V"}, "volumes": [], "command": None,
        # WORKPKG-CW1：RunOptions 新增 stdin／tty／args（保持終端開關與 args 傳遞）。
        "stdin": False, "tty": False, "args": None,
        "primary_port": None,  # WORKPKG-BQ1：主埠欄位（None＝後端通用規則計算）
    }


def test_list_and_get_app(client, tenant):
    _create_app(client)
    listing = client.get("/v1/apps", headers=HDRS)
    assert listing.status_code == 200
    assert len(listing.json()) == 1
    app_id = listing.json()[0]["id"]
    got = client.get(f"/v1/apps/{app_id}", headers=HDRS)
    assert got.status_code == 200
    assert got.json()["name"] == "web"


def test_update_app(client, tenant):
    _create_app(client)
    app_id = client.get("/v1/apps", headers=HDRS).json()[0]["id"]
    resp = client.patch(
        f"/v1/apps/{app_id}",
        json={"replicas": 3, "cpu_millicores": 500},
        headers=HDRS,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["replicas"] == 3
    assert body["cpu_millicores"] == 500


def test_delete_app_releases_subdomain(client, tenant, db_session):
    _create_app(client)
    app_id = client.get("/v1/apps", headers=HDRS).json()[0]["id"]
    resp = client.delete(f"/v1/apps/{app_id}", headers=HDRS)
    assert resp.status_code == 204

    sub = db_session.query(Subdomain).filter(Subdomain.app_id == app_id).one()
    assert sub.status == SubdomainStatus.IN_RECOVERY
    assert sub.recoverable_at is not None

    # Gone from the list.
    assert client.get("/v1/apps", headers=HDRS).json() == []
    # 404 on direct get.
    assert client.get(f"/v1/apps/{app_id}", headers=HDRS).status_code == 404


def test_invalid_app_name_rejected(client, tenant):
    resp = _create_app(client, name="BAD_NAME")
    assert resp.status_code == 400
    assert "應用名稱" in resp.json()["detail"]


def test_reserved_app_name_rejected(client, tenant):
    resp = _create_app(client, name="www")
    assert resp.status_code == 400
    assert "保留字" in resp.json()["detail"]


def test_app_requires_tenant(client):
    resp = _create_app(client)
    assert resp.status_code == 404
    assert "租戶尚未建立" in resp.json()["detail"]


def test_second_app_same_name_gets_suffix(client, tenant):
    _create_app(client, name="web")
    resp = _create_app(client, name="web", image="redis:7")
    assert resp.status_code == 201
    assert resp.json()["subdomain"] == "web-alice-2.apps.hwyuan.uk"


def test_quota_enforced(client, tenant, db_session):
    tenant.quota_apps = 1
    db_session.commit()
    assert _create_app(client).status_code == 201
    resp = _create_app(client, name="web2")
    assert resp.status_code == 403
    assert "配額" in resp.json()["detail"]


def test_audit_log_written(client, tenant, db_session):
    from app.models import AuditLog

    _create_app(client)
    logs = db_session.query(AuditLog).filter(AuditLog.action == "app.create").all()
    assert len(logs) == 1
    assert logs[0].tenant_id == tenant.id
