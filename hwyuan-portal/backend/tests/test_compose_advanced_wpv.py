"""Compose advanced conversion tests (task 2.6)."""
from __future__ import annotations

HDRS = {"X-Test-Sub": "test-sub-alice"}


def _compose(**overrides):
    base = {
        "services": {
            "web": {
                "image": "nginx:latest",
                "ports": ["8080:80"],
                "healthcheck": {"test": ["CMD", "curl", "-f", "http://localhost/"]},
                "depends_on": {"db": {"condition": "service_healthy"}},
            },
            "db": {"image": "postgres:16"},
        },
        "volumes": {"pgdata": None},
    }
    base.update(overrides)
    return base


def test_validate_ok_with_healthcheck_and_conditional_depends(client, tenant):
    resp = client.post("/v1/stacks:validate", json=_compose(), headers=HDRS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ok"] is True
    assert body["blocked"] == []
    fields = {(e["service"], e["field"]) for e in body["services"]}
    assert ("web", "healthcheck") in fields
    assert ("web", "depends_on") in fields
    assert ("web", "ports") in fields


def test_validate_blocks_build_field(client, tenant):
    compose = _compose()
    compose["services"]["web"]["build"] = {"context": "."}
    resp = client.post("/v1/stacks:validate", json=compose, headers=HDRS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ok"] is False
    assert any(e["field"] == "build" and e["status"] == "blocked" for e in body["blocked"])


def test_convert_advanced_refuses_build_with_builds_pointer(client, tenant):
    compose = _compose()
    compose["services"]["api"] = {"build": {"context": "./api"}}
    resp = client.post("/v1/stacks:convert-advanced", json=compose, headers=HDRS)
    assert resp.status_code == 400
    assert "/v1/builds" in resp.json()["detail"]


def test_convert_advanced_normalizes_depends_on_and_ports(client, tenant):
    resp = client.post("/v1/stacks:convert-advanced", json=_compose(), headers=HDRS)
    assert resp.status_code == 200, resp.text
    definition = resp.json()["definition"]
    web = next(s for s in definition["services"] if s["name"] == "web")
    assert web["depends_on"] == ["db"]
    assert web["depends_on_condition"] == {"db": "service_healthy"}
    assert web["container_ports"] == [80]
    assert web["healthcheck"] is not None
    volumes = {v["name"] for v in definition["volumes"]}
    assert volumes == {"pgdata"}


def test_validate_blocks_external_network(client, tenant):
    compose = _compose()
    compose["networks"] = {"ext": {"external": True}}
    resp = client.post("/v1/stacks:validate", json=compose, headers=HDRS)
    body = resp.json()
    assert body["ok"] is False
    assert any("networks" in e["field"] for e in body["blocked"])


def test_validate_requires_services(client, tenant):
    resp = client.post("/v1/stacks:validate", json={"services": {}}, headers=HDRS)
    assert resp.status_code == 400
