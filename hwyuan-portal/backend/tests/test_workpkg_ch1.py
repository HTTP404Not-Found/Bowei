"""工作包 CH1：app 詳情頁三缺陷回归测试。

1. 重啟非同步：真集群 202 快速返回＋背景 worker 写结果
   （router 层测试见 test_workpkg_v4.py::test_restart_real_backend_returns_202_pending_and_worker_verifies；
   此文件补 worker 失败路径）
2. 状态跟 live 对齐：ArgoCD Degraded（ProgressDeadlineExceeded）但集群仍有
   ready 副本 → 维持／标回 RUNNING，不误标 ERROR；live 没 ready → 维持原判定
3. 事件有真来源：AuditLog REST history 端点＋SSE subscribe history 回放
"""
from collections import defaultdict

from app.jobs import app_deploy_sync as ads
from app.models import App, AppStatus, AuditLog
from app.services import k8s_app_ops
from app.services.events import Event, EventBus, bus

HDRS = {"X-Test-Sub": "test-sub-alice"}


def _mk_app(client, name="ch1app"):
    resp = client.post(
        "/v1/apps",
        json={"name": name, "image": "nginx:latest", "replicas": 1,
              "cpu_millicores": 250, "memory_mb": 256},
        headers=HDRS,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


class _Actual:
    """_writeback 的 ActualApplication stub（只用到 error/health_status/sync_status）。"""

    error = None
    health_status = "Degraded"
    sync_status = "Synced"


class _ReadyOps:
    implements_real_ops = True

    def __init__(self, ready):
        self._ready = ready

    def deployment_ready(self, app, namespace):
        return self._ready


# ---------------------------------------------------------------- 状态跟 live 对齐


def test_writeback_degraded_but_live_ready_keeps_running(client, tenant, db_session, monkeypatch):
    """CH1：ArgoCD Degraded 但集群 readyReplicas ≥ 1 → RUNNING（不误标 ERROR）。"""
    app_id = _mk_app(client)
    app = db_session.query(App).filter(App.id == app_id).one()
    app.status = AppStatus.ERROR
    db_session.commit()
    monkeypatch.setattr("app.services.k8s_exec_real.resolve_namespace", lambda a: "t-test")
    monkeypatch.setattr(k8s_app_ops, "get_app_ops", lambda: _ReadyOps(1))
    summary = defaultdict(int)
    changed = ads._writeback(db_session, app, _Actual(), summary)
    assert changed is True
    assert app.status == AppStatus.RUNNING
    assert summary["running"] == 1
    audits = [a.action for a in db_session.query(AuditLog).filter(AuditLog.target == app_id).all()]
    assert "app.status_running" in audits


def test_writeback_degraded_and_live_not_ready_marks_error(client, tenant, db_session, monkeypatch):
    """CH1：live 没有 ready 副本 → 维持原 ERROR 判定（不放宽真故障）。"""
    app_id = _mk_app(client)
    app = db_session.query(App).filter(App.id == app_id).one()
    app.status = AppStatus.RUNNING
    db_session.commit()
    monkeypatch.setattr("app.services.k8s_exec_real.resolve_namespace", lambda a: "t-test")
    monkeypatch.setattr(k8s_app_ops, "get_app_ops", lambda: _ReadyOps(0))
    summary = defaultdict(int)
    ads._writeback(db_session, app, _Actual(), summary)
    assert app.status == AppStatus.ERROR
    assert summary["errored"] == 1


def test_writeback_mock_backend_falls_back_to_old_behavior(client, tenant, db_session):
    """CH1：mock backend（无法查 live）→ 原判定（Degraded → ERROR）。"""
    app_id = _mk_app(client)
    app = db_session.query(App).filter(App.id == app_id).one()
    app.status = AppStatus.RUNNING
    db_session.commit()
    summary = defaultdict(int)
    ads._writeback(db_session, app, _Actual(), summary)
    assert app.status == AppStatus.ERROR


# ---------------------------------------------------------------- 事件真来源


def test_app_events_endpoint_returns_audit_rows(client, tenant):
    """CH1：事件 history REST 端点（真来源＝AuditLog）有行，且 404 语义一致。"""
    app_id = _mk_app(client)
    resp = client.post(f"/v1/apps/{app_id}:restart", headers=HDRS)
    assert resp.status_code == 200, resp.text  # mock backend 同步路径
    r = client.get(f"/v1/apps/{app_id}/events", headers=HDRS)
    assert r.status_code == 200, r.text
    rows = r.json()
    assert isinstance(rows, list) and rows
    assert any(row["type"] == "app.restart" for row in rows)
    assert all({"id", "time", "type", "detail"} <= set(row) for row in rows)
    # 404：不存在的 app（同款租户隔离语义）
    assert client.get("/v1/apps/nope/events", headers=HDRS).status_code == 404


def test_bus_subscribe_replays_history_for_tenant():
    """CH1：SSE 订阅回放近期 history（租户 channel 只收自己的事件）。"""
    b = EventBus()
    b.publish(Event(type="app.restarted", tenant_id="t1", payload={"x": 1}))
    b.publish(Event(type="node.scaled", tenant_id="t2", payload={"y": 2}))
    q1 = b.subscribe("t1", replay=True)
    assert q1.qsize() == 1
    assert q1.get_nowait().type == "app.restarted"
    qa = b.subscribe("*", replay=True)
    assert qa.qsize() == 2
    q0 = b.subscribe("t1")  # 默认不回放（向后相容）
    assert q0.qsize() == 0


# ---------------------------------------------------------------- 重启 worker 失败路径


def test_restart_worker_failure_records_audit_and_event(client, monkeypatch, tenant, db_session):
    """CH1：背景 worker 失败（UID 未换／逾时）→ app.restart_failed 事件区可见。"""
    import app.routers.apps as apps_router

    class FailOps:
        implements_real_ops = True

        def trigger_restart(self, app, namespace):
            return {
                "method": "rollout-restart",
                "deployment": "d",
                "pods_before": [],
                "pods_after": [],
                "pending": True,
            }

        def await_restart(self, app, namespace, trigger, timeout_s=90, sleep=None):
            raise k8s_app_ops.AppOpsError("rollout restart 後 pod UID 没換，未真重建")

    monkeypatch.setattr(k8s_app_ops, "get_app_ops", lambda: FailOps())
    spawned = []
    monkeypatch.setattr(apps_router, "_spawn_background", lambda fn, *args: spawned.append((fn, args)))
    app_id = _mk_app(client)
    resp = client.post(f"/v1/apps/{app_id}:restart", headers=HDRS)
    assert resp.status_code == 202, resp.text
    assert len(spawned) == 1
    fn, args = spawned[0]
    fn(*args, session_factory=lambda: db_session)
    audits = [a.action for a in db_session.query(AuditLog).filter(AuditLog.target == app_id).all()]
    assert "app.restart_failed" in audits
    types = [e.type for e in bus.history]
    assert "app.restart_failed" in types


def test_restart_worker_timeout_records_pending_not_failed(client, monkeypatch, tenant, db_session):
    """QF1：背景 worker 逾時（RestartTimeoutError）→ app.restart_pending（重啟中／pending），非 restart_failed。"""
    import app.routers.apps as apps_router

    class TimeoutOps:
        implements_real_ops = True

        def trigger_restart(self, app, namespace):
            return {
                "method": "rollout-restart",
                "deployment": "d",
                "pods_before": [],
                "pods_after": [],
                "pending": True,
            }

        def await_restart(self, app, namespace, trigger, timeout_s=90, sleep=None):
            raise k8s_app_ops.RestartTimeoutError("重啟等待逾時（90s）：pod 尚未就緒（可能等待節點資源）")

    monkeypatch.setattr(k8s_app_ops, "get_app_ops", lambda: TimeoutOps())
    spawned = []
    monkeypatch.setattr(apps_router, "_spawn_background", lambda fn, *args: spawned.append((fn, args)))
    app_id = _mk_app(client)
    resp = client.post(f"/v1/apps/{app_id}:restart", headers=HDRS)
    assert resp.status_code == 202, resp.text
    fn, args = spawned[0]
    fn(*args, session_factory=lambda: db_session)
    # audit 按本 app_id 過濾（不会被其他測試的事件污染）
    audits = [a.action for a in db_session.query(AuditLog).filter(AuditLog.target == app_id).all()]
    assert "app.restart_pending" in audits
    assert "app.restart_failed" not in audits
    # SSE 事件 payload：state=pending＋中文訊息（frontend event-message.ts 有對應標籤）
    pend = [e for e in bus.history if e.type == "app.restart_pending"]
    assert pend, "缺少 app.restart_pending 事件"
    assert pend[-1].payload.get("state") == "pending"
    assert "等待節點資源" in pend[-1].payload.get("message", "")