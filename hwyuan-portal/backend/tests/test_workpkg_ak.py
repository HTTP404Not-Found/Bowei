"""工作包 AK 測試：1.34 PostgreSQL catalog 快取、1.40 日誌/attach API、1.38 app-reconciler 接線。

全部本機：mock HTTP client、in-memory SQLite 快取表、in-memory Argo CD client。
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import Base
from app.models import CatalogCacheEntry
from app.routers import catalog as catalog_router
from app.services import app_reconciler
from app.services.dockerhub import (
    DockerHubSearchClient,
    PostgresTTLCache,
    TTLCache,
)
from app.services.app_reconciler import (
    Action,
    ActualApplication,
    AppSpec,
    DiffReport,
    DriftItem,
    InMemoryArgoCDClient,
    diff_desired_vs_actual,
)

HDRS = {"X-Test-Sub": "test-sub-alice"}
OTHER_SUB = {"X-Test-Sub": "test-sub-nobody"}

# WORKPKG-PL1：集群准入形（ECR＋digest）的 image 才在 create/update 時 sync；
# Docker Hub 參照等 app_deploy_sync job mirror 後再 sync（見 test_workpkg_pl1.py）。
ECR = "175827184138.dkr.ecr.us-west-2.amazonaws.com"
ECR_REF = f"{ECR}/docker-hub/nginx@sha256:{'a' * 64}"


# ---------------------------------------------------------------------------
# fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def cache_db():
    """独立 in-memory SQLite，承载 catalog_cache_entries（模擬 PostgreSQL）。"""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    CatalogCacheEntry.__table__.create(bind=engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    yield factory
    engine.dispose()


@pytest.fixture()
def argo_client():
    """注入 fresh 的 in-memory Argo CD client，測試后還原 singleton。"""
    client = InMemoryArgoCDClient()
    app_reconciler.set_argocd_client(client)
    yield client
    app_reconciler.set_argocd_client(None)


def _create_app(client: TestClient, name="web", image="nginx:latest", **extra):
    resp = client.post(
        "/v1/apps",
        json={"name": name, "image": image, "replicas": 1,
              "cpu_millicores": 250, "memory_mb": 256, **extra},
        headers=HDRS,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


# ---------------------------------------------------------------------------
# 1.34 — PostgreSQL catalog 快取
# ---------------------------------------------------------------------------


def test_pg_cache_set_get_roundtrip(cache_db):
    cache = PostgresTTLCache(cache_db, ttl_s=300.0, now=lambda: 1000.0)
    assert cache.get(("nginx", 20)) is None
    cache.set(("nginx", 20), [{"repo": "library/nginx"}])
    assert cache.get(("nginx", 20)) == [{"repo": "library/nginx"}]
    # 列确實落在 DB（DoD：快取於 PostgreSQL）
    session = cache_db()
    try:
        rows = session.query(CatalogCacheEntry).all()
        assert len(rows) == 1
        assert rows[0].cache_key == "nginx|20"
        assert rows[0].query == "nginx"
        assert rows[0].result_limit == 20
    finally:
        session.close()


def test_pg_cache_expires_after_ttl(cache_db):
    clock = {"t": 1000.0}
    cache = PostgresTTLCache(cache_db, ttl_s=60.0, now=lambda: clock["t"])
    cache.set(("redis", 10), [{"repo": "library/redis"}])
    assert cache.get(("redis", 10)) is not None
    clock["t"] += 61.0  # TTL 過期
    assert cache.get(("redis", 10)) is None
    # 過期列在读到時被刪除
    session = cache_db()
    try:
        assert session.query(CatalogCacheEntry).count() == 0
    finally:
        session.close()


def test_pg_cache_purge_expired(cache_db):
    clock = {"t": 1000.0}
    cache = PostgresTTLCache(cache_db, ttl_s=60.0, now=lambda: clock["t"])
    cache.set(("a", 10), [{"repo": "a"}])
    clock["t"] += 120.0
    cache.set(("b", 10), [{"repo": "b"}])  # 未過期
    assert cache.purge_expired() == 1
    assert cache.get(("a", 10)) is None
    assert cache.get(("b", 10)) == [{"repo": "b"}]


def test_pg_cache_survives_new_instance(cache_db):
    """模擬进程重启／多副本共用：新 cache 實例读同一條目仍命中。"""
    c1 = PostgresTTLCache(cache_db, ttl_s=300.0, now=lambda: 500.0)
    c1.set(("shared", 5), [{"repo": "shared"}])
    c2 = PostgresTTLCache(cache_db, ttl_s=300.0, now=lambda: 600.0)
    assert c2.get(("shared", 5)) == [{"repo": "shared"}]


def test_search_service_uses_db_cache(cache_db):
    """DockerHubSearchClient + PostgresTTLCache：第二次查询命中 DB 快取。"""
    from tests.test_catalog_router import HUB_PAYLOAD, MockClient, MockResponse

    mock = MockClient(MockResponse(200, HUB_PAYLOAD))
    service = DockerHubSearchClient(
        client=mock,
        cache=PostgresTTLCache(cache_db, ttl_s=300.0, now=lambda: 100.0),
        throttle=None,
        now=lambda: 100.0,
        sleep=lambda _s: None,
    )
    first = service.search("nginx", limit=20)
    second = service.search("nginx", limit=20)
    assert first["cached"] is False
    assert second["cached"] is True
    assert len(mock.calls) == 1  # upstream 只被打一次
    session = cache_db()
    try:
        assert session.query(CatalogCacheEntry).count() == 1
    finally:
        session.close()


def test_router_builds_postgres_cache_by_default(monkeypatch, cache_db):
    """router 默认 backend=postgres；CATALOG_CACHE_BACKEND=memory 時退回 TTLCache。"""
    monkeypatch.setattr("app.db.SessionLocal", cache_db)
    monkeypatch.delenv("CATALOG_CACHE_BACKEND", raising=False)
    monkeypatch.setattr(catalog_router, "_search_client", None)

    default_client = catalog_router._build_search_client()
    assert isinstance(default_client.cache, PostgresTTLCache)

    monkeypatch.setenv("CATALOG_CACHE_BACKEND", "memory")
    memory_client = catalog_router._build_search_client()
    assert isinstance(memory_client.cache, TTLCache)


def test_router_search_cache_flag_with_db_backend(client, cache_db, monkeypatch):
    """端到端：router 走 DB 快取時 cached 旗标与列數正确。"""
    from tests.test_catalog_router import HUB_PAYLOAD, MockClient, MockResponse

    mock = MockClient(MockResponse(200, HUB_PAYLOAD))
    service = DockerHubSearchClient(
        client=mock,
        cache=PostgresTTLCache(cache_db, ttl_s=300.0, now=lambda: 100.0),
        throttle=None,
        now=lambda: 100.0,
        sleep=lambda _s: None,
    )
    monkeypatch.setattr(catalog_router, "_search_client", service)

    first = client.get("/v1/catalog/search", params={"q": "nginx"}).json()
    second = client.get("/v1/catalog/search", params={"q": "nginx"}).json()
    assert first["cached"] is False
    assert second["cached"] is True
    session = cache_db()
    try:
        assert session.query(CatalogCacheEntry).count() == 1
    finally:
        session.close()


# ---------------------------------------------------------------------------
# 1.40 — REST 日誌快照 + attach
# ---------------------------------------------------------------------------


def test_rest_logs_snapshot_returns_lines(client, tenant):
    app_id = _create_app(client)
    resp = client.get(f"/v1/apps/{app_id}/logs", headers=HDRS)
    assert resp.status_code == 200
    body = resp.json()
    assert body["app_id"] == app_id
    assert body["count"] == 5  # MockLogStreamer 默认 5 行
    assert "[mock]" in body["lines"][0]["line"]
    assert body["lines"][0]["stream"] == "stdout"


def test_rest_logs_respects_tail_param(client, tenant):
    app_id = _create_app(client)
    resp = client.get(f"/v1/apps/{app_id}/logs", params={"tail": 2}, headers=HDRS)
    assert resp.status_code == 200
    assert resp.json()["count"] == 2


def test_rest_logs_requires_auth(client, tenant):
    app_id = _create_app(client)
    resp = client.get(f"/v1/apps/{app_id}/logs")
    assert resp.status_code == 401


def test_rest_logs_other_tenant_gets_404(client, tenant):
    app_id = _create_app(client)
    resp = client.get(f"/v1/apps/{app_id}/logs", headers=OTHER_SUB)
    assert resp.status_code == 404


def test_rest_logs_unknown_app_404(client, tenant):
    resp = client.get("/v1/apps/does-not-exist/logs", headers=HDRS)
    assert resp.status_code == 404


def test_attach_service_mode_rejected_400(client, tenant):
    app_id = _create_app(client)  # 默认 SERVICE 模式
    resp = client.post(f"/v1/apps/{app_id}/attach", headers=HDRS)
    assert resp.status_code == 400
    assert "interactive" in resp.json()["detail"]


def test_attach_interactive_returns_501(client, tenant):
    app_id = _create_app(client, name="shell", mode="interactive")
    resp = client.post(f"/v1/apps/{app_id}/attach", headers=HDRS)
    assert resp.status_code == 501
    assert "尚未接線" in resp.json()["detail"]


def test_attach_interactive_writes_audit(client, tenant, db_session):
    from app.models import AuditLog

    app_id = _create_app(client, name="shell2", mode="interactive")
    client.post(
        f"/v1/apps/{app_id}/attach",
        params={"command": "bash"},
        headers=HDRS,
    )
    logs = (
        db_session.query(AuditLog)
        .filter(AuditLog.action == "app.attach", AuditLog.target == app_id)
        .all()
    )
    assert len(logs) == 1
    assert logs[0].detail["command"] == ["bash"]
    assert logs[0].detail["implemented"] is False


def test_attach_requires_auth(client, tenant):
    app_id = _create_app(client, name="shell3", mode="interactive")
    resp = client.post(f"/v1/apps/{app_id}/attach")
    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# 1.38 — app-reconciler 接線
# ---------------------------------------------------------------------------


def test_create_app_syncs_to_argo(client, tenant, argo_client):
    # PL1：image 已是 ECR＋digest（准入形）→ create 直接 sync
    app_id = _create_app(client, name="web", image=ECR_REF, replicas=2)
    assert "alice--web" in argo_client.applications
    actual = argo_client.applications["alice--web"]
    assert actual.image == ECR_REF
    assert actual.replicas == 2
    assert isinstance(actual.values["run_options"], dict)
    assert ("apply", "alice--web") in argo_client.calls


def test_update_app_syncs_to_argo(client, tenant, argo_client):
    # PL1：用准入形 image，create 先 sync（第一次 apply），update 再 sync（第二次）
    app_id = _create_app(client, name="web", image=ECR_REF)
    resp = client.patch(
        f"/v1/apps/{app_id}",
        json={"replicas": 5},
        headers=HDRS,
    )
    assert resp.status_code == 200
    actual = argo_client.applications["alice--web"]
    assert actual.replicas == 5
    assert argo_client.calls.count(("apply", "alice--web")) == 2


def test_delete_app_syncs_to_argo(client, tenant, argo_client):
    # PL1：用准入形 image，create 先 sync（Application 存在，delete 才有標的）
    app_id = _create_app(client, name="web", image=ECR_REF)
    assert "alice--web" in argo_client.applications
    resp = client.delete(f"/v1/apps/{app_id}", headers=HDRS)
    assert resp.status_code == 204
    assert "alice--web" not in argo_client.applications
    assert ("delete", "alice--web") in argo_client.calls


def test_sync_failure_writes_audit(client, tenant, db_session, monkeypatch):
    from app.models import AuditLog

    class FailingClient:
        def list_applications(self):
            return []

        def apply(self, spec):
            raise RuntimeError("argo cd unreachable")

        def delete(self, name):
            raise RuntimeError("argo cd unreachable")

    app_reconciler.set_argocd_client(FailingClient())
    # PL1：准入形 image 才會嘗試 sync → 失敗才寫得到 audit
    _create_app(client, name="web", image=ECR_REF)
    logs = db_session.query(AuditLog).filter(
        AuditLog.action == "app.reconcile_failed"
    ).all()
    assert len(logs) == 1
    assert "argo cd unreachable" in logs[0].detail["error"]


def test_reconcile_all_fixes_drift(client, tenant, argo_client):
    # PL1：用准入形 image，create 先 sync（否則集群側無 Application 可漂移）
    app_id = _create_app(client, name="web", image=ECR_REF)
    # 模擬集群侧漂移：image 被手改
    drifted = ActualApplication(
        name="alice--web", image="nginx:1.20", replicas=1,
        values=argo_client.applications["alice--web"].values,
    )
    argo_client.applications["alice--web"] = drifted

    report = app_reconciler.reconcile_all(_session_of(client), argo_client)
    assert report["drift"][0]["name"] == "alice--web"
    assert any(a["kind"] == "update" for a in report["actions"])
    # 修正后与 DB 一致
    assert argo_client.applications["alice--web"].image == ECR_REF


def test_reconcile_all_deletes_orphans(client, tenant, argo_client):
    _create_app(client, name="web")
    # 集群侧多出一個 DB 没有的 Application
    argo_client.applications["ghost--app"] = ActualApplication(
        name="ghost--app", image="busybox"
    )
    report = app_reconciler.reconcile_all(_session_of(client), argo_client)
    assert report["orphan"][0]["name"] == "ghost--app"
    assert "ghost--app" not in argo_client.applications


def test_diff_semantics_match_operator():
    """鏡像 app_reconciler 的 diff 语意：missing/orphan/drift → create/update/delete。"""
    desired = [
        AppSpec(name="a", image="i1", replicas=1),          # missing → create
        AppSpec(name="b", image="i2", replicas=2),          # drift → update
    ]
    actual = [
        ActualApplication(name="b", image="i2", replicas=1),
        ActualApplication(name="c", image="i3"),             # orphan → delete
    ]
    report = diff_desired_vs_actual(desired, actual)
    assert not report.clean
    assert {d.name for d in report.missing} == {"a"}
    assert {d.name for d in report.orphan} == {"c"}
    assert {d.name for d in report.drift} == {"b"}
    kinds = {a.name: a.kind for a in report.actions}
    assert kinds == {"a": "create", "b": "update", "c": "delete"}
    assert report.summary() == {"missing": 1, "orphan": 1, "drift": 1, "actions": 3}


def test_reconcile_clean_when_in_sync(client, tenant, argo_client):
    # PL1：用准入形 image，create 先 sync（否則 reconcile 會報 missing）
    _create_app(client, name="web", image=ECR_REF)
    report = app_reconciler.reconcile_all(_session_of(client), argo_client)
    assert report["missing"] == []
    assert report["orphan"] == []
    assert report["drift"] == []
    assert report["actions"] == []


def _session_of(client: TestClient):
    """从 dependency_overrides 取出測試用的 db session。"""
    from app.main import app as fastapi_app
    from app.db import get_db

    override = fastapi_app.dependency_overrides[get_db]
    gen = override()
    session = next(gen)
    return session