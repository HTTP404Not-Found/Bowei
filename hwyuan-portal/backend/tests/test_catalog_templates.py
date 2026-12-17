"""Tests for tasks 1.34 (Docker Hub search + cache) and 1.35 (templates).

All Docker Hub tests use a mock client — no real network access.
"""
from __future__ import annotations

import copy

import pytest

from app.services.dockerhub import (
    DOCKER_HUB_SEARCH_URL,
    DockerHubSearchClient,
    DockerHubUpstreamError,
    SlidingWindowThrottle,
    TTLCache,
)
from app.services.templates_data import (
    TemplateSchemaError,
    TemplateCatalog,
    load_templates,
    validate_template,
)

# --------------------------------------------------------------------------
# Mock HTTP client
# --------------------------------------------------------------------------

HUB_PAYLOAD = {
    "results": [
        {"name": "nginx", "repo_name": "library/nginx",
         "short_description": "Powers the web", "pull_count": 10**9,
         "star_count": 20000, "is_official": True},
        {"name": "redis", "repo_name": "library/redis",
         "short_description": "In-memory data store", "pull_count": 10**9,
         "star_count": 1000, "is_official": True},
    ],
    "count": 2,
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
        # responses: list of MockResponse, or a single MockResponse to repeat
        self.responses = responses
        self.calls = []  # list of (url, params)

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params))
        if isinstance(self.responses, list):
            idx = min(len(self.calls) - 1, len(self.responses) - 1)
            return self.responses[idx]
        return self.responses


def make_client(responses, **kw):
    sleeps = []
    kw.setdefault("sleep", sleeps.append)
    kw.setdefault("throttle", SlidingWindowThrottle(min_interval_s=0.0,
                                                    now=lambda: 0.0,
                                                    sleep=sleeps.append))
    return MockClient(responses), sleeps, kw


# --------------------------------------------------------------------------
# 1.34 — Docker Hub search, cache, backoff
# --------------------------------------------------------------------------

def test_search_hits_upstream_and_normalizes():
    mock, sleeps, kw = make_client(MockResponse(200, HUB_PAYLOAD))
    client = DockerHubSearchClient(client=mock, **kw)
    out = client.search("nginx")
    assert out["cached"] is False
    assert len(out["results"]) == 2
    r0 = out["results"][0]
    assert r0["repo"] == "library/nginx"
    assert r0["is_official"] is True
    assert r0["pull_count"] == 10**9
    url, params = mock.calls[0]
    assert url == DOCKER_HUB_SEARCH_URL
    assert params["query"] == "nginx"
    assert params["page"] == 1


def test_cache_hit_skips_upstream():
    mock, sleeps, kw = make_client(MockResponse(200, HUB_PAYLOAD))
    client = DockerHubSearchClient(client=mock, **kw)
    first = client.search("redis")
    second = client.search("redis")
    assert first["cached"] is False
    assert second["cached"] is True
    assert second["results"] == first["results"]
    assert len(mock.calls) == 1  # 第二次命中快取，不再打 upstream


def test_cache_ttl_expiry_refetches():
    now = [0.0]
    mock, sleeps, kw = make_client(MockResponse(200, HUB_PAYLOAD))
    kw.pop("throttle")
    kw["now"] = lambda: now[0]
    client = DockerHubSearchClient(
        client=mock, throttle=SlidingWindowThrottle(min_interval_s=0.0,
                                                    now=lambda: now[0],
                                                    sleep=sleeps.append),
        cache=TTLCache(ttl_s=100.0, now=lambda: now[0]), **kw)
    client.search("mysql")
    now[0] = 50.0
    assert client.search("mysql")["cached"] is True   # TTL 內
    now[0] = 150.0
    out = client.search("mysql")
    assert out["cached"] is False                     # TTL 過期，重新抓取
    assert len(mock.calls) == 2


def test_backoff_on_429_then_success():
    mock, sleeps, kw = make_client([
        MockResponse(429), MockResponse(200, HUB_PAYLOAD)])
    client = DockerHubSearchClient(client=mock, max_retries=3,
                                   backoff_base_s=1.0, **kw)
    out = client.search("kafka")
    assert out["cached"] is False
    assert len(mock.calls) == 2          # 第一次 429，退避後重試成功
    assert len(sleeps) == 1              # 有一次退避 sleep
    assert 0 <= sleeps[0] <= 1.0         # full jitter: [0, base]


def test_backoff_exhausted_raises():
    mock, sleeps, kw = make_client(MockResponse(503))
    client = DockerHubSearchClient(client=mock, max_retries=2,
                                   backoff_base_s=1.0, **kw)
    with pytest.raises(DockerHubUpstreamError) as exc:
        client.search("postgres")
    assert exc.value.status_code == 503
    assert len(mock.calls) == 3          # 1 次原始 + 2 次重試
    assert len(sleeps) == 2


def test_non_retryable_status_raises_immediately():
    mock, sleeps, kw = make_client(MockResponse(404))
    client = DockerHubSearchClient(client=mock, **kw)
    with pytest.raises(DockerHubUpstreamError) as exc:
        client.search("does-not-exist-xyz")
    assert exc.value.status_code == 404
    assert len(mock.calls) == 1          # 不重試
    assert sleeps == []


def test_throttle_enforces_min_interval():
    clock = [0.0]
    slept = []

    def fake_sleep(d):
        slept.append(d)
        clock[0] += d

    throttle = SlidingWindowThrottle(min_interval_s=5.0,
                                     now=lambda: clock[0], sleep=fake_sleep)
    mock = MockClient(MockResponse(200, HUB_PAYLOAD))
    client = DockerHubSearchClient(client=mock, throttle=throttle,
                                   now=lambda: clock[0], sleep=fake_sleep)
    client.search("nginx")     # 第一次不等待
    client.search("apache")    # 第二次需等 5s
    assert slept and abs(slept[0] - 5.0) < 1e-9


def test_limit_clamped_and_respected():
    payload = {"results": [
        {"name": f"img{i}", "repo_name": f"lib/img{i}", "short_description": "",
         "pull_count": i, "star_count": 0, "is_official": False}
        for i in range(50)]}
    mock = MockClient(MockResponse(200, payload))
    client = DockerHubSearchClient(client=mock, max_results=10)
    out = client.search("x", limit=999)   # 超過上限 -> clamp 到 100，但 payload 只有 50
    assert len(out["results"]) == 50
    out2 = client.search("y", limit=3)
    assert len(out2["results"]) == 3


# --------------------------------------------------------------------------
# 1.35 — templates.yaml
# --------------------------------------------------------------------------

def test_template_count_at_least_30():
    t = load_templates()
    assert len(t) >= 30


def test_database_templates_persistent_true():
    t = load_templates()
    db = [x for x in t if x["category"] == "database"]
    assert db, "should contain database-like templates"
    assert all(x["persistent"] is True for x in db)


def test_every_template_has_required_fields():
    t = load_templates()
    required = ["id", "name", "image", "category", "ports", "env",
                "persistent", "plan", "description"]
    for x in t:
        for f in required:
            assert f in x, f"{x.get('id')} missing {f}"
        assert x["ports"], f"{x['id']} has no ports"
        assert x["description"].strip(), f"{x['id']} empty description"


def test_template_ids_unique_and_slugs():
    t = load_templates()
    ids = [x["id"] for x in t]
    assert len(ids) == len(set(ids))
    import re
    assert all(re.match(r"^[a-z0-9][a-z0-9-]*$", i) for i in ids)


def test_schema_validation_rejects_bad_entries():
    good = copy.deepcopy(load_templates()[0])
    # 缺 image
    bad = {k: v for k, v in good.items() if k != "image"}
    with pytest.raises(TemplateSchemaError):
        validate_template(bad, 0)
    # database 類但 persistent=false
    bad2 = copy.deepcopy(next(x for x in load_templates()
                               if x["category"] == "database"))
    bad2["persistent"] = False
    with pytest.raises(TemplateSchemaError):
        validate_template(bad2, 0)
    # 非法 port
    bad3 = copy.deepcopy(good)
    bad3["ports"] = [{"port": 99999}]
    with pytest.raises(TemplateSchemaError):
        validate_template(bad3, 0)


def test_catalog_query_and_search():
    cat = TemplateCatalog.load()
    assert cat.count() >= 30
    nginx = cat.get("nginx")
    assert nginx is not None and nginx["image"].startswith("nginx:")
    assert cat.get("no-such-template") is None
    hits = cat.search("mysql")
    assert any(x["id"] == "mysql" for x in hits)
    db_only = cat.search(category="database")
    assert all(x["category"] == "database" for x in db_only)
    free = cat.search(plan="free")
    assert all(x["plan"] == "free" for x in free) and free