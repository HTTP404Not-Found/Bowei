"""WORKPKG-CS1 測試：app_deploy_sync state machine 的「無聲卡住」缺口。

根因（詳見 docs/WORKPKG-CS1.md）：ArgoCD health 為 Progressing／Unknown（不
Healthy 也不 Degraded、無 error condition）時，舊版 ``_writeback`` 三條路徑全部
不命中——app 永遠卡 CREATING、audit 時間線停在 ``app.image_mirrored``、URL 可能
早已 200 但狀態不回寫。CS1 補上：

1. live 仍有 ready 副本（rollout 卡住、舊 RS 在服務）→ RUNNING（＋audit）。
2. live 無 ready 副本 → ``app.deploy_stalled`` audit（每 app 節流 10 分鐘），
   不再零事件。

全部離線（in-memory SQLite＋monkeypatch），零集群呼叫、零網路請求。
"""
from __future__ import annotations

from app.jobs import app_deploy_sync
from app.models import AppStatus, AuditLog
from app.services.app_reconciler import ActualApplication

ECR_REF = (
    "175827184138.dkr.ecr.us-west-2.amazonaws.com/docker-hub/nginx"
    f"@sha256:{'a' * 64}"
)

SUMMARY_KEYS = {
    "checked": 0, "mirrored": 0, "applied": 0,
    "running": 0, "errored": 0, "stalled": 0, "stopped": 0, "errors": [],
}


def _progressing() -> ActualApplication:
    """實測 nginx-…-4 的觀測值：Synced＋Progressing、無 error condition。"""
    return ActualApplication(
        name="app-x", image=ECR_REF, replicas=1, values={},
        sync_status="Synced", health_status="Progressing", error="",
    )


def _make(db, tenant, status=AppStatus.CREATING, name="web"):
    from tests.test_workpkg_bo1 import _make_app

    return _make_app(
        db, tenant, name=name, image=ECR_REF, status=status,
        subdomain=f"{name}-alice.apps.hwyuan.uk",
    )


def _audits(db, app_id):
    return db.query(AuditLog).filter(AuditLog.target == app_id).all()


def test_progressing_live_ready_marks_running(db_session, tenant, monkeypatch):
    """rollout 卡住但舊 RS 还在服務（live ready ≥1）→ CREATING 標回 RUNNING。"""
    monkeypatch.setattr(app_deploy_sync, "_stall_notified", {})
    monkeypatch.setattr(app_deploy_sync, "_live_ready", lambda app: True)
    app = _make(db_session, tenant)
    summary = dict(SUMMARY_KEYS)
    changed = app_deploy_sync._writeback(db_session, app, _progressing(), summary)
    assert changed is True
    assert summary["running"] == 1
    db_session.refresh(app)
    assert app.status == AppStatus.RUNNING
    logs = _audits(db_session, app.id)
    assert [a.action for a in logs] == ["app.status_running"]
    assert logs[0].detail["note"] == "progressing but live ready"


def test_progressing_no_live_ready_emits_stalled_audit(db_session, tenant, monkeypatch):
    """Progressing＋無 ready 副本＋無 error → 不動狀態，但留一條 stalled audit。"""
    monkeypatch.setattr(app_deploy_sync, "_stall_notified", {})
    monkeypatch.setattr(app_deploy_sync, "_live_ready", lambda app: False)
    app = _make(db_session, tenant)
    summary = dict(SUMMARY_KEYS)
    changed = app_deploy_sync._writeback(db_session, app, _progressing(), summary)
    assert changed is False  # 狀態不变（沒有 ready 副本，不能宣稱 RUNNING）
    assert summary["stalled"] == 1
    db_session.refresh(app)
    assert app.status == AppStatus.CREATING
    logs = _audits(db_session, app.id)
    assert [a.action for a in logs] == ["app.deploy_stalled"]
    assert logs[0].detail["health"] == "Progressing"
    assert logs[0].detail["reason"] == "rollout not ready and no error condition"


def test_stalled_audit_is_throttled(db_session, tenant, monkeypatch):
    """節流：同一 app 短時間多輪只留一條 stalled audit（不洗時間線）。"""
    monkeypatch.setattr(app_deploy_sync, "_stall_notified", {})
    monkeypatch.setattr(app_deploy_sync, "_live_ready", lambda app: False)
    app = _make(db_session, tenant)
    for _ in range(3):
        app_deploy_sync._writeback(db_session, app, _progressing(), dict(SUMMARY_KEYS))
    assert len(_audits(db_session, app.id)) == 1


def test_stopped_app_not_touched(db_session, tenant, monkeypatch):
    """STOPPED 不碰：Progressing＋live ready 也不能把 STOPPED 拉起。"""
    monkeypatch.setattr(app_deploy_sync, "_stall_notified", {})
    monkeypatch.setattr(app_deploy_sync, "_live_ready", lambda app: True)
    app = _make(db_session, tenant, status=AppStatus.STOPPED)
    summary = dict(SUMMARY_KEYS)
    changed = app_deploy_sync._writeback(db_session, app, _progressing(), summary)
    assert changed is False
    assert summary["running"] == 0
    db_session.refresh(app)
    assert app.status == AppStatus.STOPPED
    assert _audits(db_session, app.id) == []


def test_unknown_health_without_ready_also_stalled(db_session, tenant, monkeypatch):
    """Unknown health（Application 剛建、尚未評估）同样不該零事件。"""
    monkeypatch.setattr(app_deploy_sync, "_stall_notified", {})
    monkeypatch.setattr(app_deploy_sync, "_live_ready", lambda app: False)
    app = _make(db_session, tenant)
    actual = ActualApplication(
        name="app-x", image=ECR_REF, sync_status="OutOfSync",
        health_status="Unknown", error="",
    )
    summary = dict(SUMMARY_KEYS)
    app_deploy_sync._writeback(db_session, app, actual, summary)
    assert summary["stalled"] == 1
    assert [a.action for a in _audits(db_session, app.id)] == ["app.deploy_stalled"]