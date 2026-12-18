"""WORKPKG-PR2：用量計量（usage_meter）測試。

fake runner 注入 metrics-server PodMetricsList JSON（不打真集群），測：
實測路徑、request×replicas 估算降级、同視窗 upsert 冪等、STOPPED／已刪除
跳过、metrics 故障降级、以及「計量後 GET /v1/usage/summary 非零」的整合驗證。
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from app.models import App, AppStatus, UsageRecord
from app.services.usage_meter import (
    _aligned_window,
    collect_pod_usage,
    meter_once,
)

HDRS = {"X-Test-Sub": "test-sub-alice"}

#: 固定「現在」：2026-12-18T12:00:00Z（正好落在 3600s 視窗邊界）。
NOW = datetime(2026, 12, 18, 12, 0, 0, tzinfo=timezone.utc)
WINDOW = 3600


def _mk_app(client, name="site", image="nginx:latest"):
    resp = client.post("/v1/apps", json={"name": name, "image": image}, headers=HDRS)
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _metrics_doc(app_id: str, cpu: str, memory: str, namespace="t-alice") -> str:
    """fake metrics-server 的 cluster-wide PodMetricsList JSON。"""
    return json.dumps(
        {
            "kind": "PodMetricsList",
            "apiVersion": "metrics.k8s.io/v1beta1",
            "items": [
                {
                    "metadata": {
                        "name": f"{name}-abc-123",
                        "namespace": namespace,
                        "labels": {"hwyuan.uk/app-id": app_id},
                    },
                    "timestamp": "2026-12-18T11:59:55Z",
                    "window": "14.9s",
                    "containers": [{"name": "app", "usage": {"cpu": cpu, "memory": memory}}],
                }
                for name in ("rz-site",)
            ],
        }
    )


def _fake_runner(doc: str):
    def runner(argv, timeout_s=60):
        assert argv[:3] == ["kubectl", "get", "--raw"]
        assert "/apis/metrics.k8s.io/v1beta1/pods" in argv[3]
        return doc

    return runner


def _failing_runner(argv, timeout_s=60):
    raise RuntimeError("metrics-server  unavailable")


def _set_running(db_session, app_id):
    app = db_session.query(App).filter(App.id == app_id).one()
    app.status = AppStatus.RUNNING
    db_session.commit()
    return app


def test_aligned_window():
    start, end = _aligned_window(NOW, WINDOW)
    assert start == NOW
    assert end == datetime(2026, 12, 18, 13, 0, 0, tzinfo=timezone.utc)
    # 非邊界時間 → 向下对齐
    mid = datetime(2026, 12, 18, 12, 37, 12, tzinfo=timezone.utc)
    start2, end2 = _aligned_window(mid, WINDOW)
    assert start2 == NOW and end2 == end


def test_collect_pod_usage_groups_by_app_label():
    app_id = "a" * 32
    doc = json.dumps(
        {
            "items": [
                {
                    "metadata": {"name": "p1", "namespace": "t-x", "labels": {"hwyuan.uk/app-id": app_id}},
                    "containers": [{"name": "app", "usage": {"cpu": "500m", "memory": "128Mi"}}],
                },
                {
                    "metadata": {"name": "p2", "namespace": "t-x", "labels": {"hwyuan.uk/app-id": app_id}},
                    "containers": [{"name": "app", "usage": {"cpu": "250123456n", "memory": "1024Ki"}}],
                },
                # 无 app-id label 的 pod（system）→ 排除
                {"metadata": {"name": "kube-scheduler", "namespace": "kube-system"}, "containers": []},
            ]
        }
    )
    usage = collect_pod_usage(_fake_runner(doc))
    assert usage[app_id]["cpu_millicores"] == 500 + 250  # nanocores → millicores
    assert usage[app_id]["memory_mib"] == 128 + 1


def test_meter_writes_measured_record(client, db_session, tenant):
    app_id = _mk_app(client)
    _set_running(db_session, app_id)
    summary = meter_once(
        db_session,
        runner=_fake_runner(_metrics_doc(app_id, "500m", "256Mi")),
        now=NOW,
        window_seconds=WINDOW,
    )
    assert summary["measured"] == 1 and summary["estimated"] == 0
    assert summary["records_created"] == 1 and summary["errors"] == []

    rec = db_session.query(UsageRecord).filter(UsageRecord.app_id == app_id).one()
    assert rec.tenant_id == tenant.id
    # SQLite 回傳 naive datetime（無 tzinfo）→ 去掉 tz 比較
    assert rec.period_start.replace(tzinfo=None) == NOW.replace(tzinfo=None)
    assert rec.period_end.replace(tzinfo=None) == datetime(
        2026, 12, 18, 13, 0, 0, tzinfo=None
    )
    # 0.5 core × 1h；256MiB = 0.25GiB × 1h
    assert rec.cpu_core_hours == 0.5
    assert rec.memory_gb_hours == 0.25
    # cost = 0.5×5 + 0.25×1 = 2.75 → 3 cents
    assert rec.cost_cents == 3


def test_meter_estimates_from_requests_when_no_metrics(client, db_session, tenant):
    app_id = _mk_app(client)
    app = _set_running(db_session, app_id)
    app.cpu_millicores = 400
    app.memory_mb = 512
    app.replicas = 2
    db_session.commit()
    summary = meter_once(
        db_session,
        runner=_fake_runner(json.dumps({"items": []})),  # metrics 空
        now=NOW,
        window_seconds=WINDOW,
    )
    assert summary["estimated"] == 1 and summary["measured"] == 0
    rec = db_session.query(UsageRecord).filter(UsageRecord.app_id == app_id).one()
    # 估算：400m×2 = 0.8 core-h；512Mi×2 = 1GiB-h
    assert rec.cpu_core_hours == 0.8
    assert rec.memory_gb_hours == 1.0
    assert rec.cost_cents == int(round(0.8 * 5 + 1.0 * 1))  # 5


def test_meter_upserts_same_window(client, db_session, tenant):
    app_id = _mk_app(client)
    _set_running(db_session, app_id)
    runner = _fake_runner(_metrics_doc(app_id, "500m", "256Mi"))
    s1 = meter_once(db_session, runner=runner, now=NOW, window_seconds=WINDOW)
    assert s1["records_created"] == 1
    # 同小時再跑（rates 變大）→ 更新同一筆，不新增
    runner2 = _fake_runner(_metrics_doc(app_id, "1000m", "512Mi"))
    s2 = meter_once(db_session, runner=runner2, now=datetime(2026, 12, 18, 12, 30, tzinfo=timezone.utc), window_seconds=WINDOW)
    assert s2["records_created"] == 0 and s2["records_updated"] == 1
    recs = db_session.query(UsageRecord).filter(UsageRecord.app_id == app_id).all()
    assert len(recs) == 1
    assert recs[0].cpu_core_hours == 1.0


def test_meter_skips_stopped_and_deleted(client, db_session, tenant):
    app_id = _mk_app(client)
    app = db_session.query(App).filter(App.id == app_id).one()
    app.status = AppStatus.STOPPED
    deleted_id = _mk_app(client, name="gone")
    db_session.query(App).filter(App.id == deleted_id).one().deleted_at = NOW
    db_session.commit()
    summary = meter_once(
        db_session,
        runner=_fake_runner(_metrics_doc(app_id, "500m", "256Mi")),
        now=NOW,
        window_seconds=WINDOW,
    )
    assert summary["records_created"] == 0  # STOPPED／已刪除都不計
    assert db_session.query(UsageRecord).count() == 0


def test_meter_metrics_failure_falls_back_to_estimate(client, db_session, tenant):
    app_id = _mk_app(client)
    _set_running(db_session, app_id)
    summary = meter_once(db_session, runner=_failing_runner, now=NOW, window_seconds=WINDOW)
    assert summary["errors"] and "pod metrics" in summary["errors"][0]
    assert summary["estimated"] == 1
    assert db_session.query(UsageRecord).filter(UsageRecord.app_id == app_id).count() == 1


def test_usage_summary_nonzero_after_metering(client, db_session, tenant):
    """P1-1 验收：計量一輪後 GET /v1/usage/summary 非零、apps 有該 app。"""
    app_id = _mk_app(client)
    _set_running(db_session, app_id)
    meter_once(
        db_session,
        runner=_fake_runner(_metrics_doc(app_id, "500m", "256Mi")),
        now=NOW,
        window_seconds=WINDOW,
    )
    resp = client.get("/v1/usage/summary", headers=HDRS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["totals"]["cpu_core_hours"] == 0.5
    assert body["totals"]["memory_gb_hours"] == 0.25
    assert body["totals"]["cost_cents"] == 3
    assert len(body["apps"]) == 1
    assert body["apps"][0]["app_id"] == app_id
    assert body["apps"][0]["cpu_core_hours"] == 0.5