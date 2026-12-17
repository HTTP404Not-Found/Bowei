"""2.24（UA8）：GET /v1/export 補「用量與費用摘要」＋「映像清單」。

對齊 docs/ops/account-deletion.md §3.1（匯出內容：用量與帳單、映像 digest
清單）。秘密素材仍不含——builds 只回 digest 與中繼資料；新欄位具默认值，
向後相容（旧欄位 tenant／apps／settings／audit_logs 不變）。
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.models import UsageRecord

HDRS = {"X-Test-Sub": "test-sub-alice"}


def _mk_app(client, name="site"):
    resp = client.post(
        "/v1/apps", json={"name": name, "image": "nginx:latest"}, headers=HDRS
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_export_includes_usage_summary(client, tenant, db_session):
    app = _mk_app(client)
    now = datetime.now(timezone.utc)
    db_session.add(
        UsageRecord(
            tenant_id=tenant.id,
            app_id=app["id"],
            period_start=now - timedelta(days=5),
            period_end=now,
            cpu_core_hours=3.0,
            memory_gb_hours=2.0,
            storage_gb_hours=1.0,
            network_gb=2.5,
            cost_cents=300,
        )
    )
    db_session.commit()

    resp = client.get("/v1/export", headers=HDRS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["usage"]["totals"]["cpu_core_hours"] == 3.0
    assert body["usage"]["totals"]["network_gb"] == 2.5
    assert body["usage"]["totals"]["cost_cents"] == 300
    assert body["usage"]["tenant_id"] == tenant.id


def test_export_includes_build_jobs_with_digest_fields(client, tenant):
    resp = client.post(
        "/v1/builds",
        json={"repo_url": "https://github.com/acme/site", "image_name": "site"},
        headers=HDRS,
    )
    assert resp.status_code == 201, resp.text
    build_id = resp.json()["id"]

    resp = client.get("/v1/export", headers=HDRS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert len(body["builds"]) == 1
    b = body["builds"][0]
    assert b["id"] == build_id
    assert b["repo_url"] == "https://github.com/acme/site"
    assert b["repo_ref"] == "main"
    assert b["image_name"] == "site"
    assert b["status"] == "queued"  # 離線環境無 runner，如實回報、不偽造 digest
    assert b["image_digest"] is None


def test_export_new_fields_default_for_empty_tenant(client, tenant):
    resp = client.get("/v1/export", headers=HDRS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["builds"] == []
    assert body["usage"]["totals"]["cpu_core_hours"] == 0
    assert body["usage"]["totals"]["cost_cents"] == 0
