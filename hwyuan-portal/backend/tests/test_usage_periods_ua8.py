"""2.5（UA8）：GET /v1/usage/summary 的 period_start／period_end 窗口參數。

service 層（summarize_tenant）本就支援統計窗口，UA8 補 router 接線與驗證：
格式錯誤／窗口起 > 訖 → 400；窗口過濾只計算重疊的 usage_records。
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


def _seed(db_session, tenant, app, *, start, end, cpu=1.0, net=1.0, cost=100):
    db_session.add(
        UsageRecord(
            tenant_id=tenant.id,
            app_id=app["id"],
            period_start=start,
            period_end=end,
            cpu_core_hours=cpu,
            memory_gb_hours=1.0,
            storage_gb_hours=1.0,
            network_gb=net,
            cost_cents=cost,
        )
    )
    db_session.commit()


def _seed_two_windows(db_session, tenant, app):
    """一筆旧（60–45 天前）、一筆新（5 天前–now）。"""
    now = datetime.now(timezone.utc)
    _seed(
        db_session, tenant, app,
        start=now - timedelta(days=60), end=now - timedelta(days=45),
        cpu=5.0, cost=500,
    )
    _seed(
        db_session, tenant, app,
        start=now - timedelta(days=5), end=now,
        cpu=2.0, cost=200,
    )


def test_period_start_window_filters_old_records(client, tenant, db_session):
    app = _mk_app(client)
    _seed_two_windows(db_session, tenant, app)
    now = datetime.now(timezone.utc)
    resp = client.get(
        "/v1/usage/summary",
        params={"period_start": (now - timedelta(days=30)).isoformat()},
        headers=HDRS,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    # 只有新紀錄（cpu=2.0）落在窗口內；旧紀錄（cpu=5.0）被排除
    assert body["totals"]["cpu_core_hours"] == 2.0
    assert body["totals"]["cost_cents"] == 200


def test_period_window_between_two_records(client, tenant, db_session):
    app = _mk_app(client)
    _seed_two_windows(db_session, tenant, app)
    now = datetime.now(timezone.utc)
    resp = client.get(
        "/v1/usage/summary",
        params={
            "period_start": (now - timedelta(days=90)).isoformat(),
            "period_end": (now - timedelta(days=30)).isoformat(),
        },
        headers=HDRS,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    # 窗口 [90 天前, 30 天前] 只涵蓋旧紀錄（cpu=5.0）
    assert body["totals"]["cpu_core_hours"] == 5.0
    assert body["totals"]["cost_cents"] == 500


def test_invalid_period_format_returns_400(client, tenant):
    resp = client.get(
        "/v1/usage/summary", params={"period_start": "not-a-date"}, headers=HDRS
    )
    assert resp.status_code == 400
    assert "ISO 8601" in resp.json()["detail"]


def test_period_start_after_period_end_returns_400(client, tenant):
    resp = client.get(
        "/v1/usage/summary",
        params={"period_start": "2026-12-17", "period_end": "2026-12-01"},
        headers=HDRS,
    )
    assert resp.status_code == 400
    assert "period_start" in resp.json()["detail"]
