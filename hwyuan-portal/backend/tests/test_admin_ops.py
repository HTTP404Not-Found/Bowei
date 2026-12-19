"""Operator API tests (task 1.54): nodes, ASG, rebalance."""
from __future__ import annotations

from app.models import App, AutoscalingGroup, AuditLog, Node

# Operator identity: X-Test-Sub fallback has no groups, so these tests
# override get_principal to inject an operator principal.
from app.auth import get_principal
from app.schemas import Principal

OPERATOR = Principal(sub="test-sub-op", username="op", groups=["operators"])


def _as_operator(client):
    from app.main import app as fastapi_app

    fastapi_app.dependency_overrides[get_principal] = lambda: OPERATOR


def _teardown_operator(client):
    from app.main import app as fastapi_app

    fastapi_app.dependency_overrides.pop(get_principal, None)


def _seed_node(db_session, name="node-1", status="active"):
    node = Node(
        name=name,
        instance_type="m5.large",
        status=status,
        cpu_capacity_millicores=8000,
        memory_capacity_mb=16384,
        zone="ap-northeast-1a",
    )
    db_session.add(node)
    db_session.commit()
    return node


def _seed_asg(db_session, name="asg-tenant", node_ids=None):
    asg = AutoscalingGroup(
        asg_name=name,
        min_size=1,
        max_size=4,
        desired_size=2,
        instance_type="m5.large",
        node_ids=node_ids or [],
    )
    db_session.add(asg)
    db_session.commit()
    return asg


def test_nodes_requires_operator(client):
    resp = client.get("/v1/admin/nodes", headers={"X-Test-Sub": "test-sub-alice"})
    assert resp.status_code == 403


def test_list_nodes(client, db_session, tenant):
    _as_operator(client)
    try:
        _seed_node(db_session, "node-1")
        _seed_node(db_session, "node-2", status="draining")
        resp = client.get("/v1/admin/nodes")
        assert resp.status_code == 200
        names = [n["name"] for n in resp.json()]
        assert names == ["node-1", "node-2"]  # all statuses visible to operators
    finally:
        _teardown_operator(client)


def test_asg_get_and_patch(client, db_session, tenant):
    _as_operator(client)
    try:
        _seed_asg(db_session)
        resp = client.get("/v1/admin/autoscaling/groups/asg-tenant")
        assert resp.status_code == 200
        assert resp.json()["desired_size"] == 2

        resp = client.patch(
            "/v1/admin/autoscaling/groups/asg-tenant",
            json={"desired_size": 3, "max_size": 6},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["desired_size"] == 3
        assert resp.json()["max_size"] == 6

        logs = (
            db_session.query(AuditLog)
            .filter(AuditLog.action == "admin.asg.update")
            .all()
        )
        assert len(logs) == 1
        assert logs[0].detail["desired_size"] == {"from": 2, "to": 3}
    finally:
        _teardown_operator(client)


def test_asg_patch_invalid_range(client, db_session, tenant):
    _as_operator(client)
    try:
        _seed_asg(db_session)
        resp = client.patch(
            "/v1/admin/autoscaling/groups/asg-tenant", json={"min_size": 9}
        )
        assert resp.status_code == 400
    finally:
        _teardown_operator(client)


def test_asg_missing_404(client, db_session, tenant):
    _as_operator(client)
    try:
        resp = client.get("/v1/admin/autoscaling/groups/nope")
        assert resp.status_code == 404
    finally:
        _teardown_operator(client)


def test_rebalance_writes_audit_log(client, db_session, tenant):
    _as_operator(client)
    try:
        _seed_node(db_session, "node-1")
        _seed_node(db_session, "node-2")
        _seed_node(db_session, "node-3", status="draining")  # excluded
        resp = client.post(
            "/v1/admin/rebalance", json={"reason": "capacity"}
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["action"] == "planned"
        assert [c["name"] for c in body["candidates"]] == ["node-1", "node-2"]

        logs = (
            db_session.query(AuditLog)
            .filter(AuditLog.action == "admin.rebalance")
            .all()
        )
        assert len(logs) == 1
        assert logs[0].detail["reason"] == "capacity"
    finally:
        _teardown_operator(client)


def test_rebalance_scoped_to_asg(client, db_session, tenant):
    _as_operator(client)
    try:
        n1 = _seed_node(db_session, "node-1")
        n2 = _seed_node(db_session, "node-2")
        _seed_asg(db_session, "asg-a", node_ids=[n1.id])
        resp = client.post(
            "/v1/admin/rebalance", json={"asg_name": "asg-a", "reason": "test"}
        )
        assert resp.status_code == 200
        assert [c["name"] for c in resp.json()["candidates"]] == ["node-1"]
    finally:
        _teardown_operator(client)


def test_rebalance_unknown_asg_404(client, db_session, tenant):
    _as_operator(client)
    try:
        resp = client.post("/v1/admin/rebalance", json={"asg_name": "nope"})
        assert resp.status_code == 404
    finally:
        _teardown_operator(client)

# ---------- 刪除租戶／新用戶 20 美金 ----------
def test_new_tenant_gets_20_usd(db_session):
    from app.services.tenants import create_tenant

    t = create_tenant(db_session, "carol", cognito_sub="sub-carol")
    assert t.wallet.balance_cents == 2000


def test_delete_tenant_requires_operator(client, tenant):
    resp = client.delete(f"/v1/admin/tenants/{tenant.id}", headers={"X-Test-Sub": "test-sub-alice"})
    assert resp.status_code == 403


def test_delete_tenant_purges_everything(client, tenant, db_session, monkeypatch):
    from app.models import App, AuditLog, Tenant, Wallet

    from app.services import tenant_purge

    calls = []
    monkeypatch.setattr(tenant_purge, "_spawn", lambda fn: calls.append(fn))
    db_session.add(App(tenant_id=tenant.id, name="web", image="nginx"))
    db_session.commit()
    tid = tenant.id
    _as_operator(client)
    try:
        resp = client.delete(f"/v1/admin/tenants/{tid}")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["username"] == "alice" and body["apps_removed"] == 1
        assert client.delete(f"/v1/admin/tenants/{tid}").status_code == 404
    finally:
        _teardown_operator(client)
    db_session.expire_all()
    assert db_session.query(Tenant).count() == 0
    assert db_session.query(App).count() == 0
    assert db_session.query(Wallet).count() == 0
    assert db_session.query(AuditLog).filter(AuditLog.action == "admin.tenant.delete").count() == 1
    assert len(calls) == 1  # 叢集清理排進背景，不在請求內執行


def test_delete_tenant_blocked_by_legal_hold(client, tenant, db_session):
    from app.models import LegalHold

    db_session.add(LegalHold(case_number="C1", tenant_id=tenant.id, created_by="op"))
    db_session.commit()
    _as_operator(client)
    try:
        assert client.delete(f"/v1/admin/tenants/{tenant.id}").status_code == 409
    finally:
        _teardown_operator(client)
