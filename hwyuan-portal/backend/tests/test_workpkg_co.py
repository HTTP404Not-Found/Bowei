"""工作包 CO：1.33 首次登入建租戶、1.39 Route 53 介面、1.53/1.54 rebalance
語義、1.62 stack :update/:diff 的補漏測試。"""
from __future__ import annotations

import pytest

from app.auth import get_principal
from app.models import AuditLog, Node, Plan, RebalanceState, Tenant
from app.schemas import Principal
from app.services import route53 as r53

HDRS = {"X-Test-Sub": "test-sub-alice"}

# Operator 身分注入（沿用 tests/test_admin_ops.py 的模式）。
OPERATOR = Principal(sub="test-sub-op", username="op", groups=["operators"])


def _as_operator(client):
    from app.main import app as fastapi_app

    fastapi_app.dependency_overrides[get_principal] = lambda: OPERATOR


def _teardown_operator(client):
    from app.main import app as fastapi_app

    fastapi_app.dependency_overrides.pop(get_principal, None)


@pytest.fixture(autouse=True)
def _fresh_route53():
    """Route53 client 是模块级单例；每个测试前后重置避免记录泄漏。"""
    r53.reset_route53_client()
    yield
    r53.reset_route53_client()


def _create_app(client, name="web", image="nginx:latest", replicas=1, cpu=250, mem=256):
    resp = client.post(
        "/v1/apps",
        json={
            "name": name,
            "image": image,
            "replicas": replicas,
            "cpu_millicores": cpu,
            "memory_mb": mem,
        },
        headers=HDRS,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _create_stack(client, name="blog"):
    payload = {
        "name": name,
        "services": [
            {"name": "web", "image": "nginx:latest", "replicas": 1,
             "cpu_millicores": 250, "memory_mb": 256},
            {"name": "db", "image": "postgres:16", "replicas": 1,
             "cpu_millicores": 500, "memory_mb": 512, "depends_on": []},
        ],
        "volumes": [{"name": "pgdata", "size_mb": 2048, "persistent": True}],
    }
    resp = client.post("/v1/stacks", json=payload, headers=HDRS)
    assert resp.status_code == 202, resp.text  # WORKPKG-BZ7：非同步部署契約
    return resp.json()


def _seed_node(db_session, name="node-1", status="active", **usage):
    node = Node(
        name=name,
        instance_type="m5.large",
        status=status,
        cpu_capacity_millicores=8000,
        memory_capacity_mb=16384,
        zone="ap-northeast-1a",
        **usage,
    )
    db_session.add(node)
    db_session.commit()
    return node


# ---------------------------------------------------------------------------
# 1.33 — 首次登入 → 建租戶（配額來自方案）
# ---------------------------------------------------------------------------


def test_first_login_creates_tenant_with_plan(client, db_session):
    plan = Plan(
        code="shared-mini", name="Shared Mini",
        quota_apps=3, quota_cpu=1000, quota_memory_mb=1024,
    )
    db_session.add(plan)
    db_session.commit()

    resp = client.post(
        "/v1/tenants", json={"username": "carol"},
        headers={"X-Test-Sub": "test-sub-carol"},
    )
    assert resp.status_code == 201, resp.text

    tenant = db_session.query(Tenant).filter(Tenant.username == "carol").one()
    assert tenant.plan_id == plan.id
    assert (tenant.quota_apps, tenant.quota_cpu, tenant.quota_memory_mb) == (3, 1000, 1024)
    assert tenant.namespace == "t-carol"
    assert tenant.wallet is not None


def test_first_login_without_plan_uses_defaults(client, db_session):
    resp = client.post(
        "/v1/tenants", json={"username": "dave"},
        headers={"X-Test-Sub": "test-sub-dave"},
    )
    assert resp.status_code == 201, resp.text

    tenant = db_session.query(Tenant).filter(Tenant.username == "dave").one()
    assert tenant.plan_id is None
    assert (tenant.quota_apps, tenant.quota_cpu, tenant.quota_memory_mb) == (5, 2000, 2048)


# ---------------------------------------------------------------------------
# 1.39 — Route 53 介面（服務層＋HTTP 層）
# ---------------------------------------------------------------------------


def test_route53_wildcard_record():
    rec = r53.ensure_wildcard_record("apps.hwyuan.uk", ["203.0.113.10"])
    assert rec.name == "*.apps.hwyuan.uk"
    records = r53.get_route53_client().list_records("apps.hwyuan.uk")
    assert [r.name for r in records] == ["*.apps.hwyuan.uk"]


def test_route53_tcp_zone_per_label_record():
    rec = r53.upsert_subdomain_record(
        "svc-1", "tcp.hwyuan.uk", ["198.51.100.7"], record_type="A"
    )
    assert rec is not None
    assert rec.name == "svc-1.tcp.hwyuan.uk"
    assert r53.delete_subdomain_record("svc-1", "tcp.hwyuan.uk", "A") is True
    assert r53.get_route53_client().list_records("tcp.hwyuan.uk") == []


def test_route53_apps_zone_needs_no_per_label_record():
    # apps.hwyuan.uk 由單一萬用記錄覆蓋（architecture.md）：不建 per-label。
    assert r53.upsert_subdomain_record("web-alice", "apps.hwyuan.uk", ["203.0.113.10"]) is None
    assert r53.delete_subdomain_record("web-alice", "apps.hwyuan.uk") is False


def test_route53_rejects_undelegated_zone():
    with pytest.raises(r53.Route53Error):
        r53.upsert_subdomain_record("x", "evil.example.com", ["1.2.3.4"])


def test_dns_zones_endpoint(client, tenant):
    resp = client.get("/v1/dns/zones", headers=HDRS)
    assert resp.status_code == 200
    body = resp.json()
    assert body["zones"] == ["apps.hwyuan.uk", "tcp.hwyuan.uk", "node.hwyuan.uk"]
    assert body["wildcard_zones"] == ["apps.hwyuan.uk"]


def test_dns_records_requires_operator(client, tenant):
    resp = client.post(
        "/v1/dns/records",
        json={"zone": "tcp.hwyuan.uk", "name": "svc-1.tcp.hwyuan.uk",
              "type": "A", "values": ["198.51.100.7"]},
        headers=HDRS,
    )
    assert resp.status_code == 403


def test_dns_upsert_and_delete_with_audit(client, db_session, tenant):
    _as_operator(client)
    try:
        resp = client.post(
            "/v1/dns/records",
            json={"zone": "tcp.hwyuan.uk", "name": "svc-1.tcp.hwyuan.uk",
                  "type": "A", "values": ["198.51.100.7"], "ttl": 300},
        )
        assert resp.status_code == 201, resp.text
        log = db_session.query(AuditLog).filter(AuditLog.action == "dns.record.upsert").one()
        assert log.target == "svc-1.tcp.hwyuan.uk"

        listing = client.get("/v1/dns/records", params={"zone": "tcp.hwyuan.uk"})
        assert listing.status_code == 200
        assert len(listing.json()) == 1

        deleted = client.delete(
            "/v1/dns/records",
            params={"zone": "tcp.hwyuan.uk", "name": "svc-1.tcp.hwyuan.uk", "type": "A"},
        )
        assert deleted.status_code == 200
        assert db_session.query(AuditLog).filter(
            AuditLog.action == "dns.record.delete"
        ).count() == 1
    finally:
        _teardown_operator(client)


# ---------------------------------------------------------------------------
# 1.53 — PATCH /v1/apps/{id}：配額、HPA、autoscaling、rebalance
# ---------------------------------------------------------------------------


def test_update_app_rejects_over_quota(client, tenant):
    app = _create_app(client)
    resp = client.patch(
        f"/v1/apps/{app['id']}", json={"cpu_millicores": 3000}, headers=HDRS
    )
    assert resp.status_code == 403
    assert "配額" in resp.json()["detail"]


def test_update_app_hpa_blocks_manual_replicas(client, tenant):
    app = _create_app(client)
    resp = client.patch(
        f"/v1/apps/{app['id']}",
        json={"autoscaling": {"enabled": True, "min_replicas": 1, "max_replicas": 3}},
        headers=HDRS,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["run_options"]["autoscaling"]["enabled"] is True

    blocked = client.patch(f"/v1/apps/{app['id']}", json={"replicas": 2}, headers=HDRS)
    assert blocked.status_code == 400
    assert "HPA" in blocked.json()["detail"]


def test_update_app_rebalance_flag_audited(client, tenant, db_session):
    app = _create_app(client)
    resp = client.patch(f"/v1/apps/{app['id']}", json={"rebalance": True}, headers=HDRS)
    assert resp.status_code == 200, resp.text

    log = db_session.query(AuditLog).filter(
        AuditLog.action == "app.update", AuditLog.target == app["id"]
    ).one()
    assert log.detail["rebalance"] is True
    assert "rebalance" in log.detail["fields"]


# ---------------------------------------------------------------------------
# 1.54 — cordon / drain / 節點用量 / rebalance 暫停與門檻
# ---------------------------------------------------------------------------


def test_cordon_drain_uncordon_flow(client, db_session, tenant):
    _as_operator(client)
    try:
        node = _seed_node(db_session, "node-1")

        resp = client.post(f"/v1/admin/nodes/{node.id}:cordon")
        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == "cordoned"
        log = db_session.query(AuditLog).filter(
            AuditLog.action == "admin.node.cordon"
        ).one()
        assert log.target == "node-1"

        # cordoned 可 drain；draining 不可再 cordon／uncordon。
        drained = client.post(f"/v1/admin/nodes/{node.id}:drain")
        assert drained.status_code == 200
        assert drained.json()["status"] == "draining"
        assert client.post(f"/v1/admin/nodes/{node.id}:cordon").status_code == 400
        assert client.post(f"/v1/admin/nodes/{node.id}:uncordon").status_code == 400
    finally:
        _teardown_operator(client)


def test_nodes_report_usage_fields(client, db_session, tenant):
    _as_operator(client)
    try:
        _seed_node(
            db_session, "node-u",
            cpu_used_millicores=1234, memory_used_mb=567, pod_count=3,
        )
        resp = client.get("/v1/admin/nodes")
        assert resp.status_code == 200
        body = resp.json()[0]
        assert body["cpu_used_millicores"] == 1234
        assert body["memory_used_mb"] == 567
        assert body["pod_count"] == 3
    finally:
        _teardown_operator(client)


def test_rebalance_pause_blocks_plan_then_resume(client, db_session, tenant):
    _as_operator(client)
    try:
        _seed_node(db_session, "node-1")

        paused = client.post("/v1/admin/rebalance", json={"action": "pause"})
        assert paused.status_code == 200, paused.text
        assert paused.json()["action"] == "paused"
        assert paused.json()["paused"] is True

        blocked = client.post("/v1/admin/rebalance", json={"reason": "x"})
        assert blocked.status_code == 409

        resumed = client.post("/v1/admin/rebalance", json={"action": "resume"})
        assert resumed.status_code == 200
        assert resumed.json()["action"] == "resumed"

        planned = client.post("/v1/admin/rebalance", json={"reason": "y"})
        assert planned.status_code == 200
        assert planned.json()["action"] == "planned"

        actions = [
            row.action
            for row in db_session.query(AuditLog)
            .filter(AuditLog.action.like("admin.rebalance%"))
            .all()
        ]
        assert "admin.rebalance.pause" in actions
        assert "admin.rebalance.resume" in actions
    finally:
        _teardown_operator(client)


def test_rebalance_threshold_persisted(client, db_session, tenant):
    _as_operator(client)
    try:
        resp = client.post(
            "/v1/admin/rebalance",
            json={"action": "plan", "threshold_percent": 75, "reason": "t"},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["threshold_percent"] == 75

        state = db_session.query(RebalanceState).filter(
            RebalanceState.scope == "global"
        ).one()
        assert state.threshold_percent == 75
        assert state.paused is False

        log = db_session.query(AuditLog).filter(
            AuditLog.action == "admin.rebalance"
        ).one()
        assert log.detail["threshold_percent"] == 75
    finally:
        _teardown_operator(client)


def test_rebalance_execute_action(client, db_session, tenant):
    _as_operator(client)
    try:
        _seed_node(db_session, "node-1")
        resp = client.post(
            "/v1/admin/rebalance", json={"action": "execute", "reason": "now"}
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["action"] == "executed"

        log = db_session.query(AuditLog).filter(
            AuditLog.action == "admin.rebalance.execute"
        ).one()
        assert log.detail["reason"] == "now"
    finally:
        _teardown_operator(client)


# ---------------------------------------------------------------------------
# 1.62 — stack :update 只同步有變動的服务、具名卷資料保留
# ---------------------------------------------------------------------------


def test_update_stack_diff_in_audit(client, tenant, db_session):
    stack = _create_stack(client)
    resp = client.patch(
        f"/v1/stacks/{stack['id']}:update",
        json={
            "services": [
                {"name": "web", "image": "nginx:1.27", "replicas": 1,
                 "cpu_millicores": 250, "memory_mb": 256},
                {"name": "db", "image": "postgres:16", "replicas": 1,
                 "cpu_millicores": 500, "memory_mb": 512, "depends_on": []},
                {"name": "cache", "image": "redis:7", "replicas": 1,
                 "cpu_millicores": 100, "memory_mb": 128},
            ]
        },
        headers=HDRS,
    )
    assert resp.status_code == 200, resp.text

    log = db_session.query(AuditLog).filter(
        AuditLog.action == "stack.update"
    ).one()
    assert log.detail["changed"] == ["web"]
    assert log.detail["unchanged"] == ["db"]
    assert log.detail["added"] == ["cache"]
    assert log.detail["removed"] == []


def test_update_stack_retains_named_volumes(client, tenant, db_session):
    stack = _create_stack(client)  # 內含 persistent 卷 pgdata
    resp = client.patch(
        f"/v1/stacks/{stack['id']}:update", json={"volumes": []}, headers=HDRS
    )
    assert resp.status_code == 200, resp.text

    definition = resp.json()["definition"]
    assert definition["volumes"] == []
    assert "pgdata" in definition["retained_volumes"]

    log = db_session.query(AuditLog).filter(
        AuditLog.action == "stack.update"
    ).one()
    assert log.detail["retained_volumes"] == ["pgdata"]

def test_update_stack_removed_service_deletes_application(client, tenant, db_session, monkeypatch):
    """從 stack 拿掉服務時，對應叢集端 Application 要一併移除。"""
    from app.services import stack_deploy

    deleted: list[str] = []

    class _Fake:
        def delete(self, name):
            deleted.append(name)

    monkeypatch.setattr(stack_deploy, "get_argocd_client", lambda: _Fake())
    stack = _create_stack(client)
    resp = client.patch(
        f"/v1/stacks/{stack['id']}:update",
        json={"services": [{"name": "web", "image": "nginx:1.27"}]},
        headers=HDRS,
    )
    assert resp.status_code == 200, resp.text
    assert len(deleted) == 1 and deleted[0].endswith("db") or "db" in deleted[0]
    log = db_session.query(AuditLog).filter(AuditLog.action == "stack.update").one()
    assert log.detail["removed"] == ["db"]
    assert log.detail["applications_deleted"] == deleted


def test_stack_service_public_host_only_for_web_services(client, tenant):
    """有 HTTP 埠的服務拿公開網址；資料庫類內部埠不對外。"""
    resp = client.post(
        "/v1/stacks",
        json={
            "name": "shop",
            "services": [
                {"name": "web", "image": "nginx:latest", "container_ports": [80]},
                {"name": "db", "image": "mariadb:11", "container_ports": [3306]},
            ],
        },
        headers=HDRS,
    )
    assert resp.status_code == 202, resp.text
    got = client.get(f"/v1/stacks/{resp.json()['id']}", headers=HDRS).json()
    assert list(got["service_urls"]) == ["web"]
    assert got["service_urls"]["web"].startswith("web-shop-")
    assert got["service_urls"]["web"].endswith(".apps.hwyuan.uk")


def test_stack_services_get_app_rows(client_and_db=None):
    """sync_service_apps：每個服務一列 App，被拿掉的服務軟刪除。"""
    from app.db import SessionLocal
    from app.models import App, Stack, Tenant
    from app.services import stack_deploy

    db = SessionLocal()
    try:
        tenant = db.query(Tenant).first()
        if tenant is None:
            tenant = Tenant(username="alice", cognito_sub="sub-x", namespace="t-alice")
            db.add(tenant)
            db.flush()
        stack = Stack(
            tenant_id=tenant.id,
            name="shop",
            status="running",
            definition={
                "services": [
                    {"name": "web", "image": "nginx", "container_ports": [80]},
                    {"name": "db", "image": "mysql", "container_ports": [3306]},
                ]
            },
        )
        db.add(stack)
        db.commit()
        ids = stack_deploy.sync_service_apps(db, tenant, stack)
        assert set(ids) == {"web", "db"}
        web = db.get(App, ids["web"])
        assert web.name == "shop-web" and web.subdomain
        assert db.get(App, ids["db"]).subdomain is None
        stack.definition = {"services": [stack.definition["services"][0]]}
        db.commit()
        ids2 = stack_deploy.sync_service_apps(db, tenant, stack)
        assert set(ids2) == {"web"}
        assert db.get(App, ids["db"]).deleted_at is not None
        from app.services.app_reconciler import spec_for

        assert spec_for(db, web) is None
    finally:
        db.close()
