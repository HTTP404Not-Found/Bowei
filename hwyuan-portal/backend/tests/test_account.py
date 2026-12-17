"""task 2.24: GET /v1/export 與 DELETE /v1/tenants/me。"""
import pytest

from app.models import AuditLog, Registry


HEADERS = {"X-Test-Sub": "test-sub-alice"}


# ---------- GET /v1/export ----------
def test_export_requires_tenant(client):
    resp = client.get("/v1/export", headers={"X-Test-Sub": "sub-unknown"})
    assert resp.status_code == 404
    assert resp.json()["detail"] == "租戶尚未建立"


def test_export_requires_auth(client):
    resp = client.get("/v1/export")
    assert resp.status_code == 401


def test_export_empty_tenant(client, tenant):
    resp = client.get("/v1/export", headers=HEADERS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["tenant"]["username"] == "alice"
    assert body["tenant"]["namespace"] == "t-alice"
    assert body["apps"] == []
    assert body["settings"]["quota_apps"] == 5
    assert body["settings"]["ecr_prefix"] == "t-alice"
    assert body["settings"]["subdomain_base_domain"]


def test_export_includes_apps(client, tenant):
    client.post(
        "/v1/apps",
        json={"name": "web", "image": "nginx:latest"},
        headers=HEADERS,
    )
    resp = client.get("/v1/export", headers=HEADERS)
    assert resp.status_code == 200, resp.text
    apps = resp.json()["apps"]
    assert len(apps) == 1
    assert apps[0]["name"] == "web"
    assert apps[0]["image"] == "nginx:latest"
    assert apps[0]["subdomain"]  # <app>-alice 已配發


# ---------- DELETE /v1/tenants/me ----------
def test_delete_account_returns_task_list(client, tenant):
    resp = client.delete("/v1/tenants/me", headers=HEADERS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["tenant_id"] == tenant.id
    assert body["namespace"] == "t-alice"
    assert body["ecr_prefix"] == "t-alice"
    assert body["deleted"] is False
    resources = {t["resource"] for t in body["tasks"]}
    assert resources == {"namespace", "ecr", "secrets", "dns", "cognito", "database"}
    assert all(t["action"] and t["detail"] for t in body["tasks"])


def test_delete_account_does_not_really_delete(client, tenant, db_session):
    resp = client.delete("/v1/tenants/me", headers=HEADERS)
    assert resp.status_code == 200
    # 租戶仍在，可正常查詢
    assert client.get("/v1/tenants/me", headers=HEADERS).status_code == 200
    # 寫入 audit log
    log = (
        db_session.query(AuditLog)
        .filter(AuditLog.action == "account.delete_requested")
        .one_or_none()
    )
    assert log is not None
    assert log.detail["dry_run"] is True


def test_delete_account_lists_secrets_and_dns(client, tenant, db_session):
    db_session.add(
        Registry(
            tenant_id=tenant.id,
            name="ghcr",
            registry_host="ghcr.io",
            secret_ref="arn:aws:secretsmanager:us-east-1:123456789012:secret:t-alice-ghcr",
        )
    )
    db_session.commit()

    resp = client.delete("/v1/tenants/me", headers=HEADERS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["secrets"] == [
        "arn:aws:secretsmanager:us-east-1:123456789012:secret:t-alice-ghcr"
    ]
    # 明文不出現在回應任何位置
    assert "docker.io" not in resp.text
    dns_task = next(t for t in body["tasks"] if t["resource"] == "dns")
    assert "DNS" in dns_task["detail"]


def test_delete_account_requires_tenant(client):
    resp = client.delete("/v1/tenants/me", headers={"X-Test-Sub": "sub-unknown"})
    assert resp.status_code == 404


def test_delete_account_requires_auth(client):
    resp = client.delete("/v1/tenants/me")
    assert resp.status_code == 401


# ---------- 2.23／2.24 收尾（工作包 IN）：匯出含稽核紀錄、租戶自身稽核查詢 ----------
def test_export_includes_audit_logs(client, tenant):
    # 先送一筆刪除申請（會寫 account.delete_requested）
    client.delete("/v1/tenants/me", headers=HEADERS)
    resp = client.get("/v1/export", headers=HEADERS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert isinstance(body["audit_logs"], list)
    actions = {entry["action"] for entry in body["audit_logs"]}
    assert "account.delete_requested" in actions


def test_my_audit_logs_scope(client, tenant, db_session):
    from app.models import AuditLog as _AuditLog
    from app.services.tenants import create_tenant

    other = create_tenant(db_session, "bob", cognito_sub="test-sub-bob")
    db_session.add(
        _AuditLog(tenant_id=other.id, actor="system", action="bob.private.action")
    )
    db_session.commit()

    resp = client.get("/v1/tenants/me/audit-logs", headers=HEADERS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["tenant_id"] == tenant.id
    assert all(entry["tenant_id"] == tenant.id for entry in body["logs"])
    assert all(entry["action"] != "bob.private.action" for entry in body["logs"])


def test_my_audit_logs_requires_auth(client):
    resp = client.get("/v1/tenants/me/audit-logs")
    assert resp.status_code == 401


def test_my_audit_logs_requires_tenant(client):
    resp = client.get(
        "/v1/tenants/me/audit-logs", headers={"X-Test-Sub": "sub-unknown"}
    )
    assert resp.status_code == 404
