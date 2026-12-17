"""工作包 MJ：1.43 後端端點 — ``:restart``、``:run-job``、``/metrics``。

對應 docs/WORKPKG-IL.md 未解事項 1（前端「重啟／執行 job／即時 CPU 曲線」
後端無端點）。契約：

- ``POST /v1/apps/{id}:restart``   → AppRestartOut（累計 restart_count、
  audit ``app.restart``、事件 ``app.restarted``、best-effort Argo sync）。
- ``POST /v1/apps/{id}:run-job``   → JobRunOut 201（status=queued、
  audit ``app.run_job``、事件 ``app.job_queued``）。
- ``GET  /v1/apps/{id}/metrics``   → AppMetricsOut（usage_records 聚合＋
  App 当前配置；无即時叢集指標）。
- 三端點皆：不存在的應用 404「應用不存在」、跨租戶隔離、已刪除應用 404。
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.models import App, AuditLog, JobRun, JobRunStatus, UsageRecord
from app.services import events as events_svc

HDRS = {"X-Test-Sub": "test-sub-alice"}


def _mk_app(client, name="web", image="nginx:latest", **extra):
    resp = client.post(
        "/v1/apps",
        json={"name": name, "image": image, "replicas": 1,
              "cpu_millicores": 250, "memory_mb": 256, **extra},
        headers=HDRS,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _seed_usage(db_session, tenant, app, days_ago=3, cpu=2.0, mem=1.5,
                storage=0.5, net=0.25, cost=90):
    now = datetime.now(timezone.utc)
    db_session.add(
        UsageRecord(
            tenant_id=tenant.id,
            app_id=app["id"],
            period_start=now - timedelta(days=days_ago, hours=1),
            period_end=now - timedelta(days=days_ago),
            cpu_core_hours=cpu,
            memory_gb_hours=mem,
            storage_gb_hours=storage,
            network_gb=net,
            cost_cents=cost,
        )
    )
    db_session.commit()


# ---------------------------------------------------------------- restart


def test_restart_increments_count_and_syncs(client, tenant):
    app = _mk_app(client)
    resp = client.post(f"/v1/apps/{app['id']}:restart", headers=HDRS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["app_id"] == app["id"]
    assert body["restart_count"] == 1
    assert body["synced"] is True  # memory backend：best-effort apply 成功
    assert body["restarted_at"]

    # 第二次：計數累加、last_restarted_at 更新
    again = client.post(f"/v1/apps/{app['id']}:restart", headers=HDRS)
    assert again.status_code == 200
    assert again.json()["restart_count"] == 2

    # run_options 持久化restart_count（PATCH 不該把它洗掉）
    got = client.get(f"/v1/apps/{app['id']}", headers=HDRS).json()
    assert got["run_options"]["restart_count"] == 2
    assert got["run_options"].get("last_restarted_at")


def test_restart_writes_audit_and_event(client, tenant, db_session):
    app = _mk_app(client)
    client.post(f"/v1/apps/{app['id']}:restart", headers=HDRS)
    audits = (
        db_session.query(AuditLog)
        .filter(AuditLog.action == "app.restart", AuditLog.target == app["id"])
        .all()
    )
    assert len(audits) == 1
    assert audits[0].detail["restart_count"] == 1
    types = [e.type for e in events_svc.bus.history]
    assert "app.restarted" in types


def test_restart_404_for_missing_and_deleted_app(client, tenant):
    resp = client.post("/v1/apps/nope:restart", headers=HDRS)
    assert resp.status_code == 404
    assert resp.json()["detail"] == "應用不存在"

    app = _mk_app(client, name="doomed")
    assert client.delete(f"/v1/apps/{app['id']}", headers=HDRS).status_code in (200, 204)
    gone = client.post(f"/v1/apps/{app['id']}:restart", headers=HDRS)
    assert gone.status_code == 404


# --------------------------------------------------------------- run-job


def test_run_job_creates_queued_record(client, tenant, db_session):
    app = _mk_app(client, name="batch", image="busybox:latest")
    resp = client.post(f"/v1/apps/{app['id']}:run-job", headers=HDRS)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["app_id"] == app["id"]
    assert body["tenant_id"] == tenant.id
    assert body["status"] == "queued"
    assert body["detail"]["image"] == "busybox:latest"
    assert body["detail"]["mode"] == "service"  # 不限 mode，快照入 detail
    assert body["detail"]["triggered_by"] == "test-sub-alice"
    assert body["started_at"] is None and body["finished_at"] is None

    row = db_session.query(JobRun).filter(JobRun.id == body["id"]).one()
    assert row.status == JobRunStatus.QUEUED


def test_run_job_writes_audit_with_job_id_and_event(client, tenant, db_session):
    app = _mk_app(client, name="batch")
    body = client.post(f"/v1/apps/{app['id']}:run-job", headers=HDRS).json()
    audits = (
        db_session.query(AuditLog)
        .filter(AuditLog.action == "app.run_job", AuditLog.target == app["id"])
        .all()
    )
    assert len(audits) == 1
    assert audits[0].detail["job_run_id"] == body["id"]
    assert "app.job_queued" in [e.type for e in events_svc.bus.history]


def test_run_job_job_mode_app(client, tenant):
    app = _mk_app(client, name="cron", mode="job")
    body = client.post(f"/v1/apps/{app['id']}:run-job", headers=HDRS).json()
    assert body["detail"]["mode"] == "job"


def test_run_job_404_for_missing_app(client, tenant):
    resp = client.post("/v1/apps/nope:run-job", headers=HDRS)
    assert resp.status_code == 404
    assert resp.json()["detail"] == "應用不存在"


# ---------------------------------------------------------------- metrics


def test_metrics_empty_returns_zeros_and_allocation(client, tenant):
    app = _mk_app(client)
    resp = client.get(f"/v1/apps/{app['id']}/metrics", headers=HDRS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["app_id"] == app["id"]
    assert body["app_name"] == "web"
    assert body["days"] == 30
    assert body["totals"]["cpu_core_hours"] == 0
    assert body["totals"]["cost_cents"] == 0
    assert body["series"] == []
    assert body["allocation"] == {
        "replicas": 1, "cpu_millicores": 250, "memory_mb": 256,
        "persistent": False, "mode": "service",
    }


def test_metrics_aggregates_usage_records(client, tenant, db_session):
    app = _mk_app(client)
    _seed_usage(db_session, tenant, app, days_ago=2, cpu=1.0, mem=0.5,
                storage=0.25, net=0.1, cost=40)
    _seed_usage(db_session, tenant, app, days_ago=5, cpu=2.0, mem=1.0,
                storage=0.5, net=0.2, cost=60)
    resp = client.get(f"/v1/apps/{app['id']}/metrics?days=30", headers=HDRS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["totals"]["cpu_core_hours"] == 3.0
    assert body["totals"]["memory_gb_hours"] == 1.5
    assert body["totals"]["storage_gb_hours"] == 0.75
    assert body["totals"]["network_gb"] == 0.3
    assert body["totals"]["cost_cents"] == 100
    # series 依 period_start 排序（旧→新）
    series = body["series"]
    assert len(series) == 2
    assert series[0]["period_start"] < series[1]["period_start"]
    assert series[0]["cost_cents"] == 60
    assert series[1]["cost_cents"] == 40


def test_metrics_window_excludes_old_records(client, tenant, db_session):
    app = _mk_app(client)
    _seed_usage(db_session, tenant, app, days_ago=60, cpu=9.0, cost=900)
    resp = client.get(f"/v1/apps/{app['id']}/metrics?days=30", headers=HDRS)
    body = resp.json()
    assert body["series"] == []
    assert body["totals"]["cost_cents"] == 0


def test_metrics_ignores_other_tenant_records(client, tenant, db_session):
    """跨租戶隔離：他租戶的 usage_records 不該計入。"""
    from app.services.tenants import create_tenant

    app = _mk_app(client)
    other = create_tenant(db_session, "bob", cognito_sub="test-sub-bob")
    _seed_usage(db_session, other, app, days_ago=1, cpu=99.0, cost=999)
    resp = client.get(f"/v1/apps/{app['id']}/metrics", headers=HDRS)
    body = resp.json()
    assert body["series"] == []
    assert body["totals"]["cost_cents"] == 0


def test_metrics_404_for_missing_app(client, tenant):
    resp = client.get("/v1/apps/nope/metrics", headers=HDRS)
    assert resp.status_code == 404
    assert resp.json()["detail"] == "應用不存在"


# ------------------------------------------------------- 租戶隔离（POST）


def test_restart_and_run_job_isolated_per_tenant(client, tenant, db_session):
    from app.services.tenants import create_tenant

    app = _mk_app(client, name="secret-app")
    bob = create_tenant(db_session, "bob", cognito_sub="test-sub-bob")
    bob_hdrs = {"X-Test-Sub": "test-sub-bob"}
    assert client.post(f"/v1/apps/{app['id']}:restart", headers=bob_hdrs).status_code == 404
    assert client.post(f"/v1/apps/{app['id']}:run-job", headers=bob_hdrs).status_code == 404
    assert client.get(f"/v1/apps/{app['id']}/metrics", headers=bob_hdrs).status_code == 404
    # 自己的請求仍正常
    assert client.post(f"/v1/apps/{app['id']}:restart", headers=HDRS).status_code == 200