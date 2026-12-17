"""2.26 每租戶成本保護 API 接線測試（工作包 IN）。

``app/services/cost_guard.py`` 的三類檢查經 ``/v1/admin/cost-guard`` 暴露給
營運者；PAUSE 與 resume 均寫 audit_logs。
"""
from __future__ import annotations

import pytest

from app.auth import get_principal
from app.models import AuditLog
from app.routers.costguard import set_cost_guard_service
from app.schemas import Principal
from app.services.cost_guard import CostGuardService

OPERATOR = Principal(sub="test-sub-op", username="op", groups=["operators"])
HEADERS = {"X-Test-Sub": "test-sub-alice"}


@pytest.fixture()
def guard(client):
    svc = CostGuardService()
    set_cost_guard_service(svc)
    yield svc
    set_cost_guard_service(None)


def _as_operator(client):
    from app.main import app as fastapi_app

    fastapi_app.dependency_overrides[get_principal] = lambda: OPERATOR


def test_cost_guard_requires_operator(client):
    resp = client.get("/v1/admin/cost-guard", headers=HEADERS)
    assert resp.status_code == 403


def test_get_guard_config_and_records(client, guard):
    _as_operator(client)
    resp = client.get("/v1/admin/cost-guard")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["config"]["monthly_egress_limit_gb"] == 100.0
    assert body["config"]["max_open_ports"] == 20
    assert body["config"]["monthly_cost_threshold"] == 500.0
    assert body["records"] == []


def test_check_over_limit_pauses_and_audits(client, guard, tenant, db_session):
    _as_operator(client)
    resp = client.post(
        "/v1/admin/cost-guard/check",
        json={"tenant_id": tenant.id, "used_gb": 101},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["paused"] is True
    assert any("出網流量" in r for r in body["reasons"])
    assert guard.record_for(tenant.id).paused is True
    log = (
        db_session.query(AuditLog)
        .filter(AuditLog.action == "cost_guard.pause")
        .one_or_none()
    )
    assert log is not None
    assert log.tenant_id == tenant.id
    assert log.actor == OPERATOR.sub


def test_check_within_limit_allows(client, guard, tenant, db_session):
    _as_operator(client)
    resp = client.post(
        "/v1/admin/cost-guard/check",
        json={"tenant_id": tenant.id, "used_gb": 10, "open_ports": 1, "month_cost": 1},
    )
    assert resp.status_code == 200
    assert resp.json()["paused"] is False
    assert guard.record_for(tenant.id).paused is False
    assert (
        db_session.query(AuditLog).filter(AuditLog.action == "cost_guard.pause").count()
        == 0
    )


def test_check_monthly_cost_over_threshold_pauses(client, guard, tenant):
    _as_operator(client)
    resp = client.post(
        "/v1/admin/cost-guard/check",
        json={"tenant_id": tenant.id, "month_cost": 999},
    )
    assert resp.status_code == 200
    assert resp.json()["paused"] is True


def test_check_requires_metric(client, guard, tenant):
    _as_operator(client)
    resp = client.post("/v1/admin/cost-guard/check", json={"tenant_id": tenant.id})
    assert resp.status_code == 400


def test_check_unknown_tenant_404(client, guard):
    _as_operator(client)
    resp = client.post(
        "/v1/admin/cost-guard/check", json={"tenant_id": "nope", "used_gb": 1}
    )
    assert resp.status_code == 404


def test_resume_clears_pause_and_audits(client, guard, tenant, db_session):
    _as_operator(client)
    client.post(
        "/v1/admin/cost-guard/check",
        json={"tenant_id": tenant.id, "month_cost": 999},
    )
    assert guard.record_for(tenant.id).paused is True

    resp = client.post(f"/v1/admin/cost-guard/{tenant.id}/resume")
    assert resp.status_code == 200, resp.text
    assert resp.json()["paused"] is False
    assert guard.record_for(tenant.id).paused is False

    log = (
        db_session.query(AuditLog)
        .filter(AuditLog.action == "cost_guard.resume")
        .one_or_none()
    )
    assert log is not None
    assert log.detail["previous"]["paused"] is True


def test_resume_unknown_tenant_404(client, guard):
    _as_operator(client)
    resp = client.post("/v1/admin/cost-guard/nope/resume")
    assert resp.status_code == 404