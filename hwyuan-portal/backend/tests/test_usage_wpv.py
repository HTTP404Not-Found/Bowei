"""Usage summary tests (task 2.5)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.models import App, Plan, Tenant, UsageRecord

HDRS = {"X-Test-Sub": "test-sub-alice"}


def _mk_app(client, name="site", image="nginx:latest"):
    resp = client.post("/v1/apps", json={"name": name, "image": image}, headers=HDRS)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _seed_usage(db_session, tenant, app, cpu=1.5, mem=2.0, net=0.5, cost=120):
    now = datetime.now(timezone.utc)
    db_session.add(
        UsageRecord(
            tenant_id=tenant.id,
            app_id=app["id"],
            period_start=now - timedelta(days=30),
            period_end=now,
            cpu_core_hours=cpu,
            memory_gb_hours=mem,
            storage_gb_hours=1.0,
            network_gb=net,
            cost_cents=cost,
        )
    )
    db_session.commit()


def test_summary_empty_tenant_returns_zeros(client, tenant):
    resp = client.get("/v1/usage/summary", headers=HDRS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["tenant_id"] == tenant.id
    assert body["totals"]["cpu_core_hours"] == 0
    assert body["apps"] == []
    assert body["estimated_total_cents"] == body["plan_base_price_cents"]


def test_summary_aggregates_per_app(client, tenant, db_session):
    app = _mk_app(client)
    _seed_usage(db_session, tenant, app, cpu=2.0, mem=4.0, net=1.5, cost=300)
    resp = client.get("/v1/usage/summary", headers=HDRS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["totals"]["cpu_core_hours"] == 2.0
    assert body["totals"]["memory_gb_hours"] == 4.0
    assert body["totals"]["network_gb"] == 1.5
    assert body["totals"]["cost_cents"] == 300
    assert len(body["apps"]) == 1
    assert body["apps"][0]["app_name"] == "site"
    assert body["apps"][0]["cost_cents"] == 300


def test_summary_multiple_apps_and_plan_base(client, tenant, db_session):
    a1 = _mk_app(client, name="web")
    a2 = _mk_app(client, name="backend")
    _seed_usage(db_session, tenant, a1, cpu=1.0, cost=100)
    _seed_usage(db_session, tenant, a2, cpu=3.0, cost=500)

    plan = Plan(code="basic", name="Basic", price_cents=990)
    db_session.add(plan)
    db_session.commit()
    tenant.plan_id = plan.id
    db_session.commit()

    resp = client.get("/v1/usage/summary", headers=HDRS)
    body = resp.json()
    assert body["totals"]["cpu_core_hours"] == 4.0
    assert body["totals"]["cost_cents"] == 600
    assert body["plan_code"] == "basic"
    assert body["plan_base_price_cents"] == 990
    assert body["estimated_total_cents"] == 1590
    assert {a["app_name"] for a in body["apps"]} == {"web", "backend"}


def test_summary_app_filter(client, tenant, db_session):
    a1 = _mk_app(client, name="web")
    a2 = _mk_app(client, name="backend")
    _seed_usage(db_session, tenant, a1, cost=100)
    _seed_usage(db_session, tenant, a2, cost=200)
    resp = client.get(f"/v1/usage/summary?app_id={a1['id']}", headers=HDRS)
    body = resp.json()
    assert len(body["apps"]) == 1
    assert body["apps"][0]["app_id"] == a1["id"]


def test_summary_requires_tenant(client):
    # No tenant for this sub -> 404
    resp = client.get("/v1/usage/summary", headers={"X-Test-Sub": "nobody"})
    assert resp.status_code == 404
