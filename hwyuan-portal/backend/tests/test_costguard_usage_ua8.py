"""2.26（UA8）：POST /v1/admin/cost-guard/check-from-usage。

補 cost-protection.md §7「數據源未接入」缺口：出網流量與本月累計費用直接
取自 usage_records（1.43b 計量管線），營運者不再需要手動帶入指標。
cost_cents（分）換算為元後與 monthly_cost_threshold 比較；PAUSE 寫 audit_logs。
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.auth import get_principal
from app.models import AuditLog, UsageRecord
from app.routers.costguard import set_cost_guard_service
from app.schemas import Principal
from app.services.cost_guard import CostGuardService

OPERATOR = Principal(sub="test-sub-op", username="op", groups=["operators"])


@pytest.fixture()
def guard(client):
    svc = CostGuardService()
    set_cost_guard_service(svc)
    yield svc
    set_cost_guard_service(None)


def _as_operator(client):
    from app.main import app as fastapi_app

    fastapi_app.dependency_overrides[get_principal] = lambda: OPERATOR


def _seed_month_usage(db_session, tenant, *, net=0.0, cost_cents=0):
    now = datetime.now(timezone.utc)
    db_session.add(
        UsageRecord(
            tenant_id=tenant.id,
            app_id=None,
            period_start=now - timedelta(days=2),
            period_end=now,
            cpu_core_hours=1.0,
            memory_gb_hours=1.0,
            storage_gb_hours=0.0,
            network_gb=net,
            cost_cents=cost_cents,
        )
    )
    db_session.commit()


def test_check_from_usage_requires_operator(client, guard):
    # 已認證但非營運者（租戶 principal）→ 403；完全無憑證 → 401（get_principal）
    resp = client.post(
        "/v1/admin/cost-guard/check-from-usage",
        json={"tenant_id": "x"},
        headers={"X-Test-Sub": "test-sub-alice"},
    )
    assert resp.status_code == 403
    resp = client.post(
        "/v1/admin/cost-guard/check-from-usage", json={"tenant_id": "x"}
    )
    assert resp.status_code == 401


def test_check_from_usage_unknown_tenant_404(client, guard):
    _as_operator(client)
    resp = client.post(
        "/v1/admin/cost-guard/check-from-usage", json={"tenant_id": "nope"}
    )
    assert resp.status_code == 404


def test_check_from_usage_pauses_over_egress_limit(client, tenant, db_session, guard):
    _as_operator(client)
    _seed_month_usage(db_session, tenant, net=150.0, cost_cents=0)  # 150GB>100
    resp = client.post(
        "/v1/admin/cost-guard/check-from-usage", json={"tenant_id": tenant.id}
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["source"] == "usage_records"
    assert body["used_gb"] == 150.0
    assert body["month_cost"] == 0.0
    assert body["paused"] is True
    assert any("出網流量" in r for r in body["reasons"])
    audits = (
        db_session.query(AuditLog)
        .filter(AuditLog.action == "cost_guard.pause")
        .all()
    )
    assert audits
    assert audits[0].detail.get("source") == "usage_records"
    assert audits[0].detail.get("used_gb") == 150.0


def test_check_from_usage_pauses_over_monthly_cost(client, tenant, db_session, guard):
    # 費用異常单独成案：egress 未超標，只有本月累計費用超過閾值（500 元）
    _as_operator(client)
    _seed_month_usage(db_session, tenant, net=10.0, cost_cents=60000)  # 600 元
    resp = client.post(
        "/v1/admin/cost-guard/check-from-usage", json={"tenant_id": tenant.id}
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["paused"] is True
    assert body["month_cost"] == 600.0
    assert any("單月費用" in r for r in body["reasons"])


def test_check_from_usage_allows_under_limits(client, tenant, db_session, guard):
    _as_operator(client)
    _seed_month_usage(db_session, tenant, net=10.0, cost_cents=1000)  # 10GB、10 元
    resp = client.post(
        "/v1/admin/cost-guard/check-from-usage", json={"tenant_id": tenant.id}
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["paused"] is False
    assert body["reasons"] == []
    assert body["used_gb"] == 10.0
    assert body["month_cost"] == 10.0


def test_check_from_usage_ignores_last_month_records(client, tenant, db_session, guard):
    """上月的 usage_records 不計入本月檢查窗口。"""
    _as_operator(client)
    now = datetime.now(timezone.utc)
    db_session.add(
        UsageRecord(
            tenant_id=tenant.id,
            app_id=None,
            period_start=now - timedelta(days=45),
            period_end=now - timedelta(days=40),
            cpu_core_hours=1.0,
            memory_gb_hours=1.0,
            storage_gb_hours=0.0,
            network_gb=999.0,
            cost_cents=99900,
        )
    )
    db_session.commit()
    resp = client.post(
        "/v1/admin/cost-guard/check-from-usage", json={"tenant_id": tenant.id}
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["used_gb"] == 0.0
    assert body["month_cost"] == 0.0
    assert body["paused"] is False
