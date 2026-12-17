"""Stack API tests (task 1.62)."""
from __future__ import annotations

import yaml

from app.models import AuditLog, Stack

HDRS = {"X-Test-Sub": "test-sub-alice"}


def _stack_payload(name="blog", services=None, volumes=None):
    return {
        "name": name,
        "services": services
        if services is not None
        else [
            {
                "name": "web",
                "image": "nginx:latest",
                "replicas": 1,
                "cpu_millicores": 250,
                "memory_mb": 256,
            },
            {
                "name": "db",
                "image": "postgres:16",
                "replicas": 1,
                "cpu_millicores": 500,
                "memory_mb": 512,
                "depends_on": [],
            },
        ],
        "volumes": volumes
        if volumes is not None
        else [{"name": "pgdata", "size_mb": 2048, "persistent": True}],
    }


def _create_stack(client, **kwargs):
    resp = client.post("/v1/stacks", json=_stack_payload(**kwargs), headers=HDRS)
    assert resp.status_code == 202, resp.text  # WORKPKG-BZ7：非同步部署契約
    return resp.json()


# ---------- convert ----------
def test_convert_compose_to_stack_definition(client, tenant):
    compose = {
        "services": {
            "web": {
                "image": "nginx:latest",
                "ports": ["80:80"],
                "environment": {"K": "V"},
                "depends_on": ["db"],
            },
            "db": {"image": "postgres:16"},
        },
        "volumes": {"pgdata": None},
    }
    resp = client.post("/v1/stacks:convert", json=compose, headers=HDRS)
    assert resp.status_code == 200, resp.text
    definition = resp.json()
    names = {s["name"] for s in definition["services"]}
    assert names == {"web", "db"}
    web = next(s for s in definition["services"] if s["name"] == "web")
    assert web["image"] == "nginx:latest"
    assert web["env"] == {"K": "V"}
    assert web["depends_on"] == ["db"]
    pg = next(v for v in definition["volumes"] if v["name"] == "pgdata")
    assert pg["persistent"] is True


def test_convert_compose_rejects_unknown_dependency(client, tenant):
    compose = {"services": {"web": {"image": "nginx", "depends_on": ["ghost"]}}}
    resp = client.post("/v1/stacks:convert", json=compose, headers=HDRS)
    assert resp.status_code == 400


def test_convert_compose_requires_services(client, tenant):
    resp = client.post("/v1/stacks:convert", json={"volumes": {}}, headers=HDRS)
    assert resp.status_code == 400


# ---------- CRUD ----------
def test_create_and_list_stack(client, tenant, db_session):
    stack = _create_stack(client)
    # WORKPKG-BZ7：建立後 status=pending（背景 worker 推進到 running／error）。
    assert stack["status"] == "pending"
    assert stack["tenant_id"] == tenant.id

    listing = client.get("/v1/stacks", headers=HDRS)
    assert listing.status_code == 200
    assert len(listing.json()) == 1

    logs = db_session.query(AuditLog).filter(AuditLog.action == "stack.create").all()
    assert len(logs) == 1


def test_get_stack(client, tenant):
    stack = _create_stack(client)
    resp = client.get(f"/v1/stacks/{stack['id']}", headers=HDRS)
    assert resp.status_code == 200
    assert resp.json()["name"] == "blog"


def test_get_missing_stack_404(client, tenant):
    resp = client.get("/v1/stacks/nope", headers=HDRS)
    assert resp.status_code == 404


def test_stack_name_isolation_between_tenants(client, tenant, db_session):
    from app.services.tenants import create_tenant

    stack = _create_stack(client)
    create_tenant(db_session, "bob", cognito_sub="test-sub-bob")
    resp = client.get(f"/v1/stacks/{stack['id']}", headers={"X-Test-Sub": "test-sub-bob"})
    assert resp.status_code == 404


# ---------- update / diff ----------
def test_update_stack(client, tenant):
    stack = _create_stack(client)
    resp = client.patch(
        f"/v1/stacks/{stack['id']}:update",
        json={
            "services": [
                {"name": "web", "image": "nginx:1.27", "replicas": 2,
                 "cpu_millicores": 250, "memory_mb": 256},
                {"name": "db", "image": "postgres:16", "replicas": 1,
                 "cpu_millicores": 500, "memory_mb": 512},
            ]
        },
        headers=HDRS,
    )
    assert resp.status_code == 200, resp.text
    services = resp.json()["definition"]["services"]
    web = next(s for s in services if s["name"] == "web")
    assert web["image"] == "nginx:1.27"
    assert web["replicas"] == 2


def test_diff_stack(client, tenant):
    stack = _create_stack(client)
    resp = client.post(
        f"/v1/stacks/{stack['id']}:diff",
        json={
            "services": [
                {"name": "web", "image": "nginx:1.27", "replicas": 1,
                 "cpu_millicores": 250, "memory_mb": 256},
                {"name": "cache", "image": "redis:7", "replicas": 1,
                 "cpu_millicores": 100, "memory_mb": 128},
            ],
            "volumes": [{"name": "pgdata", "size_mb": 2048, "persistent": True}],
        },
        headers=HDRS,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["added"] == ["cache"]
    assert body["removed"] == ["db"]
    assert len(body["changed"]) == 1
    assert body["changed"][0]["name"] == "web"
    assert body["volume_added"] == []
    assert body["volume_removed"] == []


def test_duplicate_service_names_rejected(client, tenant):
    resp = client.post(
        "/v1/stacks",
        json=_stack_payload(
            services=[
                {"name": "web", "image": "a", "replicas": 1,
                 "cpu_millicores": 100, "memory_mb": 128},
                {"name": "web", "image": "b", "replicas": 1,
                 "cpu_millicores": 100, "memory_mb": 128},
            ],
            volumes=[],
        ),
        headers=HDRS,
    )
    assert resp.status_code == 400


# ---------- compose export ----------
def test_export_compose_yaml(client, tenant):
    stack = _create_stack(client)
    resp = client.get(f"/v1/stacks/{stack['id']}/compose.yaml", headers=HDRS)
    assert resp.status_code == 200
    doc = yaml.safe_load(resp.text)
    assert set(doc["services"]) == {"web", "db"}
    assert doc["services"]["web"]["image"] == "nginx:latest"
    assert "pgdata" in doc["volumes"]


# ---------- delete ----------
def test_delete_stack_requires_persistent_volume_confirm(client, tenant):
    stack = _create_stack(client)
    resp = client.delete(f"/v1/stacks/{stack['id']}", headers=HDRS)
    assert resp.status_code == 409
    assert "持久卷" in resp.json()["detail"]

    resp2 = client.delete(
        f"/v1/stacks/{stack['id']}?confirm_persistent_volumes=true", headers=HDRS
    )
    assert resp2.status_code == 200, resp2.text
    body = resp2.json()
    assert body["deleted"] is True
    assert body["persistent_volumes"] == ["pgdata"]

    # Gone from listing afterwards.
    assert client.get("/v1/stacks", headers=HDRS).json() == []


def test_delete_stack_without_persistent_volumes(client, tenant):
    stack = _create_stack(
        client,
        services=[
            {"name": "web", "image": "nginx", "replicas": 1,
             "cpu_millicores": 100, "memory_mb": 128}
        ],
        volumes=[],
    )
    resp = client.delete(f"/v1/stacks/{stack['id']}", headers=HDRS)
    assert resp.status_code == 200
    assert resp.json()["persistent_volumes"] == []