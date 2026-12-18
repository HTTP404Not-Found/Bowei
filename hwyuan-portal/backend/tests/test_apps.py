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
        # WORKPKG-QP1：CPU request／limit 拆分新欄位（未填＝None＝舊行為）。
        "cpu_request_millicores": None,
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


# ---------- WORKPKG-PA1: PATCH ports 驗證 + GET /ports ----------
def _app_id(client):
    return client.get("/v1/apps", headers=HDRS).json()[0]["id"]


def test_patch_ports_valid_dict_spec(client, tenant):
    _create_app(client)
    resp = client.patch(
        f"/v1/apps/{_app_id(client)}",
        json={
            "run_options": {
                "ports": [
                    {"containerPort": 8080, "expose": "http"},
                    {"containerPort": 9000, "expose": "none"},
                ]
            }
        },
        headers=HDRS,
    )
    assert resp.status_code == 200, resp.text
    ports = resp.json()["run_options"]["ports"]
    assert ports[0]["containerPort"] == 8080
    assert ports[0]["port"] == 8080  # template_ports 读 port key
    assert ports[0]["protocol"] == "TCP"
    assert ports[0]["expose"] == "http"
    assert ports[1]["containerPort"] == 9000
    assert ports[1]["expose"] == "none"


def test_patch_ports_legacy_int_still_works(client, tenant):
    _create_app(client)
    resp = client.patch(
        f"/v1/apps/{_app_id(client)}",
        json={"run_options": {"ports": [80, 3000]}},
        headers=HDRS,
    )
    assert resp.status_code == 200
    assert resp.json()["run_options"]["ports"] == [80, 3000]


def test_patch_ports_invalid_range_422_not_applied(client, tenant):
    _create_app(client)
    app_id = _app_id(client)
    resp = client.patch(
        f"/v1/apps/{app_id}", json={"run_options": {"ports": [99999]}}, headers=HDRS
    )
    assert resp.status_code == 422
    assert any("container_port" in e["path"] for e in resp.json()["detail"]["errors"])
    # 不部分生效：DB 仍是舊值
    assert (
        client.get(f"/v1/apps/{app_id}", headers=HDRS).json()["run_options"]["ports"] == [80]
    )


def test_patch_ports_duplicate_422(client, tenant):
    _create_app(client)
    resp = client.patch(
        f"/v1/apps/{_app_id(client)}",
        json={"run_options": {"ports": [80, 80]}},
        headers=HDRS,
    )
    assert resp.status_code == 422
    assert any(
        e["path"] == "run_options.ports[1]" for e in resp.json()["detail"]["errors"]
    )


def test_patch_ports_two_http_422(client, tenant):
    _create_app(client)
    resp = client.patch(
        f"/v1/apps/{_app_id(client)}",
        json={
            "run_options": {
                "ports": [
                    {"containerPort": 8080, "expose": "http"},
                    {"containerPort": 9000, "expose": "http"},
                ]
            }
        },
        headers=HDRS,
    )
    assert resp.status_code == 422


def test_patch_ports_ssh_as_http_422(client, tenant):
    _create_app(client)
    resp = client.patch(
        f"/v1/apps/{_app_id(client)}",
        json={"run_options": {"ports": [{"containerPort": 22, "expose": "http"}]}},
        headers=HDRS,
    )
    assert resp.status_code == 422


def test_patch_ports_shared_mini_tcp_allowed(client, tenant):
    # WORKPKG-QT1（2026-12-18）：shared-mini max_external_ports 0 → 65535
    # （不設限）→ 默认方案下 expose=tcp 不再回「超過方案上限 0」
    _create_app(client)
    resp = client.patch(
        f"/v1/apps/{_app_id(client)}",
        json={"run_options": {"ports": [{"containerPort": 9000, "expose": "tcp"}]}},
        headers=HDRS,
    )
    assert resp.status_code == 200, resp.text


def test_patch_ports_over_external_quota_422(client, tenant, db_session):
    # 对外埠配額仍生效：shared-std 上限 5 → 6 個 expose=tcp 超額（QT1 只放寬
    # shared-mini，其他方案配額不动）
    from app.models import TrustLevel

    tenant.trust_level = TrustLevel.STANDARD
    db_session.commit()
    client.post(
        "/v1/apps",
        json={
            "name": "web",
            "image": "nginx:latest",
            "plan": "shared-std",
            "run_options": {"ports": [80], "env": {"K": "V"}},
            "replicas": 1,
            "cpu_millicores": 250,
            "memory_mb": 256,
        },
        headers=HDRS,
    )
    ports = [{"containerPort": 9000 + i, "expose": "tcp"} for i in range(6)]
    resp = client.patch(
        f"/v1/apps/{_app_id(client)}",
        json={"run_options": {"ports": ports}},
        headers=HDRS,
    )
    assert resp.status_code == 422
    assert any(
        "超過方案上限" in e["message"] for e in resp.json()["detail"]["errors"]
    )


def test_patch_ports_audit_records_diff(client, tenant, db_session):
    from app.models import AuditLog

    _create_app(client)
    client.patch(
        f"/v1/apps/{_app_id(client)}",
        json={"run_options": {"ports": [{"containerPort": 8080, "expose": "http"}]}},
        headers=HDRS,
    )
    log = db_session.query(AuditLog).filter(AuditLog.action == "app.update").first()
    assert log is not None
    assert "ports" in log.detail["fields"]
    assert log.detail["ports"]["before"] == [80]
    assert log.detail["ports"]["after"][0]["containerPort"] == 8080


def test_get_app_ports_graceful_without_cluster(client, tenant):
    _create_app(client)
    resp = client.get(f"/v1/apps/{_app_id(client)}/ports", headers=HDRS)
    assert resp.status_code == 200
    body = resp.json()
    assert body["configured"] == [80]
    assert body["primary_port"] is None
    # 測試環境無集群 → graceful（不 5xx）
    assert body["effective"]["available"] is False
    assert body["effective"]["error"]
