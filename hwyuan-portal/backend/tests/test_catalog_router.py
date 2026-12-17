"""Router-level tests for tasks 1.34/1.35 catalog wiring.

Uses fastapi TestClient + monkeypatched search client — no real network.
"""
from __future__ import annotations

import pytest

from app.main import app as fastapi_app
from app.routers import catalog as catalog_router
from app.services.dockerhub import (
    DOCKER_HUB_SEARCH_URL,
    DockerHubSearchClient,
    DockerHubUpstreamError,
    SlidingWindowThrottle,
    TTLCache,
)


@pytest.fixture(autouse=True)
def _offline_template_port_resolution(monkeypatch):
    """WORKPKG-BQ1: catalog 範本端點預設會動態解析映像 ports（含快取）；
    既有 router 測試保持離線——把 enrich 換成直通（BQ1 专门的解析測試
    見 test_workpkg_bq1.py）。"""
    from app.services import template_ports
    monkeypatch.setattr(template_ports, "enrich_templates",
                        lambda ts, **kw: [dict(t) for t in ts])
    monkeypatch.setattr(template_ports, "enrich_template",
                        lambda t, **kw: dict(t))

# --------------------------------------------------------------------------
# Fakes
# --------------------------------------------------------------------------

HUB_PAYLOAD = {
    "results": [
        {"name": "nginx", "repo_name": "library/nginx",
         "short_description": "Powers the web", "pull_count": 10 ** 9,
         "star_count": 20000, "is_official": True},
    ],
    "count": 1,
}


class MockResponse:
    def __init__(self, status_code: int, payload=None):
        self.status_code = status_code
        self._payload = payload if payload is not None else {}

    def json(self):
        return self._payload


class MockClient:
    """Duck-typed httpx-like client; records calls, replays scripted responses."""

    def __init__(self, responses):
        self.responses = responses if isinstance(responses, list) else [responses] * 10
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params))
        return self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]


def make_service(mock_client, now_factory=None):
    """A real DockerHubSearchClient wired to a mock HTTP client (no network)."""
    clock = {"t": 0.0}

    def now():
        return clock["t"]

    sleeps = []
    return DockerHubSearchClient(
        client=mock_client,
        cache=TTLCache(ttl_s=300.0, now=now),
        throttle=SlidingWindowThrottle(min_interval_s=0.0, now=now,
                                       sleep=sleeps.append),
        now=now,
        sleep=sleeps.append,
    )


@pytest.fixture()
def patched_search(monkeypatch):
    """Replace the router's search service singleton with a mock-backed one."""
    mock = MockClient(MockResponse(200, HUB_PAYLOAD))
    service = make_service(mock)
    monkeypatch.setattr(catalog_router, "_search_client", service)
    return mock


# --------------------------------------------------------------------------
# /v1/catalog/search (1.34)
# --------------------------------------------------------------------------

def test_search_returns_normalized_results(client, patched_search):
    resp = client.get("/v1/catalog/search", params={"q": "nginx"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["query"] == "nginx"
    assert body["cached"] is False
    assert len(body["results"]) == 1
    item = body["results"][0]
    assert item["repo"] == "library/nginx"
    assert item["is_official"] is True
    # upstream was called with the documented endpoint
    assert patched_search.calls[0][0] == DOCKER_HUB_SEARCH_URL
    assert patched_search.calls[0][1]["query"] == "nginx"


def test_search_uses_cache_on_second_call(client, patched_search):
    first = client.get("/v1/catalog/search", params={"q": "redis"}).json()
    second = client.get("/v1/catalog/search", params={"q": "redis"}).json()
    assert first["cached"] is False
    assert second["cached"] is True
    # cache hit must not hit upstream again
    assert len(patched_search.calls) == 1


def test_search_upstream_error_maps_to_502(client, monkeypatch):
    mock = MockClient(MockResponse(503, {}))
    service = make_service(mock)
    service.max_retries = 0  # fail fast, no backoff sleep
    monkeypatch.setattr(catalog_router, "_search_client", service)
    resp = client.get("/v1/catalog/search", params={"q": "boom"})
    assert resp.status_code == 502
    assert "Docker Hub" in resp.json()["detail"]


def test_search_rejects_out_of_range_limit(client, patched_search):
    resp = client.get("/v1/catalog/search", params={"q": "x", "limit": 500})
    assert resp.status_code == 422


# --------------------------------------------------------------------------
# /v1/catalog/templates (1.35)
# --------------------------------------------------------------------------

def test_list_templates_returns_all_36(client):
    resp = client.get("/v1/catalog/templates")
    assert resp.status_code == 200
    body = resp.json()
    assert body["count"] == 36
    assert len(body["templates"]) == 36
    ids = {t["id"] for t in body["templates"]}
    assert "nginx" in ids and "postgres" in ids
    # every entry carries the documented fields
    for t in body["templates"]:
        assert {"id", "name", "image", "category", "ports", "persistent",
                "plan", "description"} <= set(t)


def test_list_templates_filters_by_query_and_category(client):
    resp = client.get("/v1/catalog/templates", params={"category": "database"})
    body = resp.json()
    assert body["count"] > 0
    assert all(t["category"] == "database" for t in body["templates"])
    assert all(t["persistent"] is True for t in body["templates"])

    resp = client.get("/v1/catalog/templates", params={"q": "nginx"})
    body = resp.json()
    assert body["count"] >= 1
    assert any(t["id"] == "nginx" for t in body["templates"])


def test_get_template_by_id(client):
    resp = client.get("/v1/catalog/templates/nginx")
    assert resp.status_code == 200
    body = resp.json()
    assert body["id"] == "nginx"
    assert body["image"]
    assert isinstance(body["ports"], list) and body["ports"]


def test_get_template_unknown_id_404(client):
    resp = client.get("/v1/catalog/templates/does-not-exist")
    assert resp.status_code == 404
    assert "不存在" in resp.json()["detail"]


# --------------------------------------------------------------------------
# OpenAPI surface
# --------------------------------------------------------------------------

def test_openapi_exposes_three_catalog_routes():
    paths = fastapi_app.openapi()["paths"]
    assert "/v1/catalog/search" in paths
    assert "/v1/catalog/templates" in paths
    assert "/v1/catalog/templates/{template_id}" in paths