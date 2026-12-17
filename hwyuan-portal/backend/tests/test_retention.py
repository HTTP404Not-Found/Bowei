"""2.23 保留管理 API 測試（工作包 IN）。

對應 docs/ops/retention-policy.md §3.6：政策查询／修改、purge（dry-run 與實删）、
legal hold、稽核匯出（JSON／CSV）與租戶自身稽核查詢。
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.auth import get_principal
from app.models import AuditLog, LegalHold, PurgeRun, RetentionPolicy
from app.schemas import Principal
from app.services.retention import DEFAULT_POLICIES, ensure_default_policies

OPERATOR = Principal(sub="test-sub-op", username="op", groups=["operators"])
HEADERS = {"X-Test-Sub": "test-sub-alice"}


def _as_operator(client):
    from app.main import app as fastapi_app

    fastapi_app.dependency_overrides[get_principal] = lambda: OPERATOR


def _old_log(db_session, tenant_id=None, days=400, action="old.action"):
    log = AuditLog(
        tenant_id=tenant_id,
        actor="system",
        action=action,
        created_at=datetime.now(timezone.utc) - timedelta(days=days),
    )
    db_session.add(log)
    db_session.commit()
    return log


def _fresh_log(db_session, tenant_id=None, action="fresh.action"):
    log = AuditLog(tenant_id=tenant_id, actor="system", action=action)
    db_session.add(log)
    db_session.commit()
    return log


# ---------- 權限 ----------
def test_retention_endpoints_require_operator(client):
    resp = client.get("/v1/admin/retention", headers=HEADERS)
    assert resp.status_code == 403


# ---------- GET /v1/admin/retention ----------
def test_get_retention_seeds_defaults(client):
    _as_operator(client)
    resp = client.get("/v1/admin/retention")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["count"] == len(DEFAULT_POLICIES)
    by_cat = {p["category"]: p for p in body["policies"]}
    assert by_cat["audit_logs"]["retention_days"] == 365
    assert by_cat["audit_logs"]["delete_method"] == "purge_job"
    assert by_cat["billing"]["retention_days"] is None
    assert by_cat["billing"]["delete_method"] == "manual"


# ---------- POST／PATCH /v1/admin/retention/policies ----------
def test_upsert_policy_updates_and_audits(client, db_session):
    _as_operator(client)
    ensure_default_policies(db_session)  # 先种入預設政策（flow_logs=90 天）
    resp = client.post(
        "/v1/admin/retention/policies",
        json={"category": "flow_logs", "retention_days": 120, "note": "調整測試"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["retention_days"] == 120
    # 每次修改寫入 audit_logs
    log = (
        db_session.query(AuditLog)
        .filter(AuditLog.action == "retention.policy_updated")
        .one_or_none()
    )
    assert log is not None
    assert log.actor == OPERATOR.sub
    assert log.detail["changes"]["retention_days"] == {"from": 90, "to": 120}


def test_patch_policy_partial(client, db_session):
    _as_operator(client)
    ensure_default_policies(db_session)
    resp = client.patch(
        "/v1/admin/retention/policies/audit_logs",
        json={"legal_hold": True, "hold_case": "CASE-001"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["legal_hold"] is True
    assert body["hold_case"] == "CASE-001"
    # 未提供欄位不變
    assert body["retention_days"] == 365
    assert body["delete_method"] == "purge_job"


def test_patch_unknown_category_404(client):
    _as_operator(client)
    resp = client.patch("/v1/admin/retention/policies/nope", json={"retention_days": 1})
    assert resp.status_code == 404


def test_invalid_delete_method_400(client, db_session):
    _as_operator(client)
    ensure_default_policies(db_session)
    resp = client.patch(
        "/v1/admin/retention/policies/flow_logs", json={"delete_method": "bogus"}
    )
    assert resp.status_code == 400


# ---------- POST /v1/admin/retention/purge ----------
def test_purge_dry_run_counts_only(client, db_session, tenant):
    _as_operator(client)
    _old_log(db_session, tenant_id=tenant.id)
    _fresh_log(db_session, tenant_id=tenant.id)
    resp = client.post("/v1/admin/retention/purge", params={"dry_run": True})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["dry_run"] is True
    assert body["deleted_rows"] == 1  # 只有 400 天前那筆符合
    assert body["category"] == "audit_logs"
    assert body["policy_retention_days"] == 365
    # 實際資料未被刪（dry-run 只記錄，不刪除）
    assert db_session.query(AuditLog).filter(AuditLog.action == "old.action").count() == 1
    # PurgeRun 有記錄
    run = db_session.query(PurgeRun).one_or_none()
    assert run is not None and run.dry_run is True


def test_purge_real_deletes_old_keeps_fresh(client, db_session, tenant):
    _as_operator(client)
    _old_log(db_session, tenant_id=tenant.id)
    _fresh_log(db_session, tenant_id=tenant.id)
    resp = client.post("/v1/admin/retention/purge", params={"dry_run": False})
    assert resp.status_code == 200, resp.text
    assert resp.json()["deleted_rows"] == 1
    remaining = db_session.query(AuditLog).all()
    # purge 本身也寫了一筆 retention.purge（新的，不會被删）
    actions = {log.action for log in remaining}
    assert "old.action" not in actions
    assert "retention.purge" in actions


def test_purge_unknown_category_404(client):
    _as_operator(client)
    resp = client.post("/v1/admin/retention/purge", params={"category": "nope"})
    assert resp.status_code == 404


def test_purge_non_purge_job_category_400(client):
    _as_operator(client)
    resp = client.post("/v1/admin/retention/purge", params={"category": "flow_logs"})
    assert resp.status_code == 400
    assert "基础设施" in resp.json()["detail"] or "lifecycle" in resp.json()["detail"]


def test_purge_billing_no_auto_delete_400(client):
    _as_operator(client)
    resp = client.post("/v1/admin/retention/purge", params={"category": "billing"})
    assert resp.status_code == 400


def test_purge_excludes_legal_hold_tenant(client, db_session, tenant):
    _as_operator(client)
    from app.services.tenants import create_tenant

    other = create_tenant(db_session, "bob", cognito_sub="test-sub-bob")
    _old_log(db_session, tenant_id=tenant.id, action="alice.old")
    _old_log(db_session, other.id, action="bob.old")
    _old_log(db_session, tenant_id=None, action="platform.old")  # 平台條目無租戶

    hold = client.post(
        "/v1/admin/legal-holds",
        json={"case_number": "CASE-100", "scope_type": "tenant", "tenant_id": tenant.id},
    )
    assert hold.status_code == 200, hold.text

    resp = client.post("/v1/admin/retention/purge", params={"dry_run": False})
    assert resp.status_code == 200, resp.text
    assert resp.json()["deleted_rows"] == 2  # bob 的＋平台條目；alice 的被 hold 排除
    remaining = {log.action for log in db_session.query(AuditLog).all()}
    assert "alice.old" in remaining
    assert "bob.old" not in remaining
    assert "platform.old" not in remaining


def test_platform_hold_blocks_purge_409(client, db_session):
    _as_operator(client)
    resp = client.post(
        "/v1/admin/legal-holds",
        json={"case_number": "CASE-200", "scope_type": "platform"},
    )
    assert resp.status_code == 200, resp.text
    purge = client.post("/v1/admin/retention/purge")
    assert purge.status_code == 409
    assert "legal hold" in purge.json()["detail"]


def test_category_legal_hold_blocks_purge_409(client, db_session):
    _as_operator(client)
    ensure_default_policies(db_session)
    patch = client.patch(
        "/v1/admin/retention/policies/audit_logs",
        json={"legal_hold": True, "hold_case": "CASE-300"},
    )
    assert patch.status_code == 200
    purge = client.post("/v1/admin/retention/purge")
    assert purge.status_code == 409
    assert "CASE-300" in purge.json()["detail"]


def test_purge_recorded_in_retention_view(client):
    _as_operator(client)
    client.post("/v1/admin/retention/purge", params={"dry_run": True})
    resp = client.get("/v1/admin/retention")
    by_cat = {p["category"]: p for p in resp.json()["policies"]}
    last = by_cat["audit_logs"]["last_purge"]
    assert last is not None
    assert last["dry_run"] is True


# ---------- GET /v1/admin/audit-logs/export ----------
def test_export_json_filters(client, db_session, tenant):
    _as_operator(client)
    from app.services.tenants import create_tenant

    other = create_tenant(db_session, "bob", cognito_sub="test-sub-bob")
    _fresh_log(db_session, tenant_id=tenant.id, action="alice.keep")
    _fresh_log(db_session, tenant_id=other.id, action="bob.drop")
    _fresh_log(db_session, tenant_id=tenant.id, action="alice.drop")

    resp = client.get(
        "/v1/admin/audit-logs/export",
        params={"format": "json", "tenant_id": tenant.id, "action": "alice.keep"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["count"] == 1
    assert body["logs"][0]["action"] == "alice.keep"
    assert body["logs"][0]["tenant_id"] == tenant.id


def test_export_csv(client, db_session, tenant):
    _as_operator(client)
    _fresh_log(db_session, tenant_id=tenant.id, action="csv.row")
    resp = client.get(
        "/v1/admin/audit-logs/export",
        params={"format": "csv", "tenant_id": tenant.id},
    )
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/csv")
    assert "attachment; filename=audit-logs-export.csv" in resp.headers["content-disposition"]
    text = resp.text
    assert "id,tenant_id,actor,action,target,detail,created_at" in text
    assert "csv.row" in text


def test_export_bad_format_400(client):
    _as_operator(client)
    resp = client.get("/v1/admin/audit-logs/export", params={"format": "xml"})
    assert resp.status_code == 400


def test_export_since_until_bounds(client, db_session, tenant):
    _as_operator(client)
    _old_log(db_session, tenant_id=tenant.id, days=400, action="ancient")
    _fresh_log(db_session, tenant_id=tenant.id, action="recent")
    resp = client.get(
        "/v1/admin/audit-logs/export",
        params={"since": (datetime.now(timezone.utc) - timedelta(days=1)).date().isoformat()},
    )
    assert resp.status_code == 200
    actions = {row["action"] for row in resp.json()["logs"]}
    assert "recent" in actions
    assert "ancient" not in actions


# ---------- legal holds CRUD ----------
def test_legal_hold_crud(client, db_session, tenant):
    _as_operator(client)
    created = client.post(
        "/v1/admin/legal-holds",
        json={"case_number": "CASE-400", "scope_type": "tenant", "tenant_id": tenant.id},
    )
    assert created.status_code == 200, created.text
    hold_id = created.json()["id"]
    assert created.json()["active"] is True

    listed = client.get("/v1/admin/legal-holds")
    assert listed.status_code == 200
    assert any(h["id"] == hold_id for h in listed.json()["holds"])

    released = client.delete(f"/v1/admin/legal-holds/{hold_id}")
    assert released.status_code == 200
    assert released.json()["active"] is False
    assert released.json()["released_at"] is not None

    # 重复解除 → 409
    again = client.delete(f"/v1/admin/legal-holds/{hold_id}")
    assert again.status_code == 409
    # 不存在的 hold → 404
    missing = client.delete("/v1/admin/legal-holds/does-not-exist")
    assert missing.status_code == 404


def test_legal_hold_unknown_tenant_404(client):
    _as_operator(client)
    resp = client.post(
        "/v1/admin/legal-holds",
        json={"case_number": "CASE-500", "scope_type": "tenant", "tenant_id": "nope"},
    )
    assert resp.status_code == 404


def test_legal_hold_duplicate_case_400(client, db_session, tenant):
    _as_operator(client)
    tid = tenant.id
    first = client.post(
        "/v1/admin/legal-holds",
        json={"case_number": "CASE-600", "scope_type": "tenant", "tenant_id": tid},
    )
    assert first.status_code == 200
    dup = client.post(
        "/v1/admin/legal-holds",
        json={"case_number": "CASE-600", "scope_type": "tenant", "tenant_id": tid},
    )
    assert dup.status_code == 400


def test_legal_hold_writes_audit(client, db_session):
    _as_operator(client)
    client.post(
        "/v1/admin/legal-holds",
        json={"case_number": "CASE-700", "scope_type": "platform"},
    )
    log = (
        db_session.query(AuditLog)
        .filter(AuditLog.action == "retention.legal_hold_set")
        .one_or_none()
    )
    assert log is not None
    assert log.detail["scope_type"] == "platform"


# ---------- 租戶自身稽核（§3.6.1） ----------
def test_tenant_own_audit_logs_scope(client, db_session, tenant):
    from app.services.tenants import create_tenant

    other = create_tenant(db_session, "bob", cognito_sub="test-sub-bob")
    _fresh_log(db_session, tenant_id=tenant.id, action="alice.own")
    _fresh_log(db_session, tenant_id=other.id, action="bob.own")
    _fresh_log(db_session, tenant_id=None, action="platform.internal")

    resp = client.get("/v1/tenants/me/audit-logs", headers=HEADERS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["tenant_id"] == tenant.id
    actions = {row["action"] for row in body["logs"]}
    assert "alice.own" in actions
    assert "bob.own" not in actions
    assert "platform.internal" not in actions


def test_tenant_own_audit_logs_requires_auth(client):
    resp = client.get("/v1/tenants/me/audit-logs")
    assert resp.status_code == 401


def test_tenant_own_audit_logs_requires_tenant(client):
    resp = client.get("/v1/tenants/me/audit-logs", headers={"X-Test-Sub": "sub-unknown"})
    assert resp.status_code == 404