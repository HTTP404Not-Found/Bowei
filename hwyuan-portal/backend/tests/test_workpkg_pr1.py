"""WORKPKG-PR1 tests: pod phase → status write-back (P1-1) + human-readable stalled/capacity messages (P1-2).

Root cause (details in docs/WORKPKG-PR1.md):

1. P1-1 status out of sync: ``_writeback`` only looks at ArgoCD health — when an
   Application is Progressing (or pods are all Pending, e.g. node capacity full),
   a RUNNING app is never demoted, so the list/detail page shows "Running" while
   the service is actually unavailable (t-test/rz-pvc-check, ubuntu3/ubuntu5).
   PR1 adds ``_pod_phase_sync``: after Pass C, it writes back from the real pod
   phase in the cluster.
2. P1-2 no user feedback: ``app.deploy_stalled`` only went to AuditLog (visible
   after opening the "Events & Settings" tab and seeding), detail was raw JSON.
   PR1 adds a readable Chinese ``message`` (e.g. "等待節點資源：CPU 不足") and
   publishes status events to the SSE bus.

All offline (in-memory SQLite + monkeypatched fake AppOps), zero cluster calls,
zero network requests.
"""
from __future__ import annotations

import pytest

from app.jobs import app_deploy_sync
from app.models import AppStatus, AuditLog
from app.services import k8s_app_ops
from app.services.app_reconciler import ActualApplication, InMemoryArgoCDClient
from app.services.events import bus

SUMMARY_KEYS = {
    "checked": 0, "mirrored": 0, "applied": 0,
    "running": 0, "errored": 0, "stalled": 0, "stopped": 0, "errors": [],
}


def _summary() -> dict:
    return {k: (v.copy() if isinstance(v, list) else v) for k, v in SUMMARY_KEYS.items()}


def _pod(**kw) -> dict:
    base = {
        "name": "web-abc", "phase": "Pending", "node": None, "schedulable": False,
        "schedule_reason": "", "schedule_message": "", "waiting_reason": "",
        "waiting_message": "", "last_exit_code": None, "last_exit_reason": None,
        "restarts": 0,
    }
    base.update(kw)
    return base


# Real observation (J18): 0/6 nodes are available: 2 Insufficient cpu, …
PENDING_CAPACITY = [
    _pod(
        schedule_reason="FailedScheduling",
        schedule_message="0/6 nodes are available: 2 Insufficient cpu, "
                          "3 node(s) didn't match Pod's node affinity/selector, "
                          "1 untolerated taint.",
        waiting_reason="ContainerCreating",
    )
]
RUNNING_PODS = [_pod(phase="Running", node="ip-172-31-6-23", schedulable=True)]


class _FakeOps:
    """Minimal AppOps: only the two methods ``_pod_phase_sync`` uses."""

    implements_real_ops = True

    def __init__(self, pods=None, ready=0):
        self._pods = pods if pods is not None else []
        self._ready = ready

    def app_pod_diagnostics(self, app, namespace):
        return list(self._pods)

    def deployment_ready(self, app, namespace):
        return bool(self._ready)


class _MockOps:
    implements_real_ops = False


@pytest.fixture()
def published(monkeypatch):
    """Capture SSE bus publishes (no real broadcast)."""
    events = []
    monkeypatch.setattr(bus, "publish", lambda event: events.append(event))
    return events


def _use_ops(monkeypatch, ops) -> None:
    monkeypatch.setattr(k8s_app_ops, "get_app_ops", lambda: ops)
    monkeypatch.setattr(
        "app.services.k8s_exec_real.resolve_namespace", lambda a: "t-test"
    )


def _audits(db, app_id):
    return db.query(AuditLog).filter(AuditLog.target == app_id).all()


# ---------------------------------------------------------------------------
# 1) _humanize_pod_issue: pod diagnostics -> readable Chinese reason
# ---------------------------------------------------------------------------


def test_humanize_cpu_insufficient():
    msg = app_deploy_sync._humanize_pod_issue(PENDING_CAPACITY)
    assert msg == "等待節點資源：CPU 不足"


def test_humanize_memory_insufficient():
    pods = [_pod(schedule_reason="FailedScheduling",
                 schedule_message="0/3 nodes are available: 1 Insufficient memory.")]
    assert app_deploy_sync._humanize_pod_issue(pods) == "等待節點資源：記憶體不足"


def test_humanize_generic_failed_scheduling():
    pods = [_pod(schedule_reason="FailedScheduling",
                 schedule_message="0/3 nodes are available: 3 node(s) had untolerated taint.")]
    assert app_deploy_sync._humanize_pod_issue(pods) == "等待節點調度：排程失敗"


def test_humanize_crashloop_and_image_pull_and_exit_zero():
    crash = [_pod(phase="Running", waiting_reason="CrashLoopBackOff", restarts=5)]
    assert "CrashLoopBackOff" in app_deploy_sync._humanize_pod_issue(crash)
    pull = [_pod(waiting_reason="ImagePullBackOff")]
    assert "映像拉取失敗" in app_deploy_sync._humanize_pod_issue(pull)
    exit0 = [_pod(phase="Failed", last_exit_code=0)]
    assert "exit 0" in app_deploy_sync._humanize_pod_issue(exit0)


def test_humanize_empty_pods_uses_workload_failure():
    assert app_deploy_sync._humanize_pod_issue([], "ReplicaFailure: admission webhook denied") \
        == "工作負載建立失敗：ReplicaFailure: admission webhook denied"
    assert "尚未建立任何 Pod" in app_deploy_sync._humanize_pod_issue([])


# ---------------------------------------------------------------------------
# 2) _pod_phase_sync: pod phase -> status write-back (P1-1)
# ---------------------------------------------------------------------------


def test_pod_phase_demotes_running_to_error_when_pods_pending(db_session, tenant, monkeypatch, published):
    from tests.test_workpkg_bo1 import _make_app

    app = _make_app(db_session, tenant, status=AppStatus.RUNNING)
    _use_ops(monkeypatch, _FakeOps(pods=PENDING_CAPACITY, ready=0))
    summary = _summary()
    changed = app_deploy_sync._pod_phase_sync(db_session, app, summary)
    assert changed is True
    db_session.refresh(app)
    assert app.status == AppStatus.ERROR
    assert summary["errored"] == 1
    audits = _audits(db_session, app.id)
    assert [a.action for a in audits] == ["app.status_error"]
    assert "CPU 不足" in audits[0].detail["reason"]
    assert published and published[0].type == "app.status_error"
    assert "CPU 不足" in published[0].payload["reason"]
    # payload must not carry cluster-internal fields like node
    assert "node" not in published[0].payload


def test_pod_phase_promotes_creating_to_running_when_ready(db_session, tenant, monkeypatch):
    from tests.test_workpkg_bo1 import _make_app

    app = _make_app(db_session, tenant, status=AppStatus.CREATING)
    _use_ops(monkeypatch, _FakeOps(pods=RUNNING_PODS, ready=1))
    summary = _summary()
    changed = app_deploy_sync._pod_phase_sync(db_session, app, summary)
    assert changed is True
    db_session.refresh(app)
    assert app.status == AppStatus.RUNNING
    assert summary["running"] == 1
    assert [a.action for a in _audits(db_session, app.id)] == ["app.status_running"]


def test_pod_phase_marks_suspended_app_stopped(db_session, tenant, published):
    """Billing suspension (replicas=0, only written by suspension.py) -> STOPPED.

    Pure DB decision: must not need the cluster (no ops patching at all).
    """
    from tests.test_workpkg_bo1 import _make_app

    app = _make_app(db_session, tenant, status=AppStatus.RUNNING)
    app.replicas = 0
    app.subdomain = None
    db_session.commit()
    summary = _summary()
    changed = app_deploy_sync._pod_phase_sync(db_session, app, summary)
    assert changed is True
    db_session.refresh(app)
    assert app.status == AppStatus.STOPPED
    assert summary["stopped"] == 1
    assert [a.action for a in _audits(db_session, app.id)] == ["app.status_stopped"]
    assert published and published[0].type == "app.status_stopped"


def test_pod_phase_does_not_demote_stopped(db_session, tenant, monkeypatch):
    from tests.test_workpkg_bo1 import _make_app

    app = _make_app(db_session, tenant, status=AppStatus.STOPPED)
    _use_ops(monkeypatch, _FakeOps(pods=PENDING_CAPACITY, ready=0))
    changed = app_deploy_sync._pod_phase_sync(db_session, app, _summary())
    assert changed is False
    db_session.refresh(app)
    assert app.status == AppStatus.STOPPED


def test_pod_phase_skips_mock_backend(db_session, tenant, monkeypatch):
    from tests.test_workpkg_bo1 import _make_app

    app = _make_app(db_session, tenant, status=AppStatus.RUNNING)
    _use_ops(monkeypatch, _MockOps())
    changed = app_deploy_sync._pod_phase_sync(db_session, app, _summary())
    assert changed is False
    db_session.refresh(app)
    assert app.status == AppStatus.RUNNING


# ---------------------------------------------------------------------------
# 3) stalled event: readable message + SSE publish (P1-2)
# ---------------------------------------------------------------------------


def _progressing() -> ActualApplication:
    return ActualApplication(
        name="app-x", image="nginx", replicas=1, values={},
        sync_status="Synced", health_status="Progressing", error="",
    )


def test_note_stalled_has_message_and_publishes(db_session, tenant, monkeypatch, published):
    from tests.test_workpkg_bo1 import _make_app

    app = _make_app(db_session, tenant, status=AppStatus.CREATING)
    monkeypatch.setattr(app_deploy_sync, "_stall_notified", {})
    monkeypatch.setattr(app_deploy_sync, "_pod_diagnostics", lambda a: PENDING_CAPACITY)
    summary = _summary()
    app_deploy_sync._note_stalled(db_session, app, _progressing(), summary)
    assert summary["stalled"] == 1
    audits = _audits(db_session, app.id)
    assert [a.action for a in audits] == ["app.deploy_stalled"]
    assert "CPU 不足" in audits[0].detail["message"]
    assert published and published[0].type == "app.deploy_stalled"
    assert "CPU 不足" in published[0].payload["message"]


# ---------------------------------------------------------------------------
# 4) run_once integration: Progressing + all pods Pending -> ERROR (P1-1 end-to-end)
# ---------------------------------------------------------------------------


def test_run_once_demotes_running_app_with_pending_pods(db_session, tenant, monkeypatch):
    from app.services import app_reconciler
    from tests.test_workpkg_bo1 import _make_app

    app_reconciler.set_argocd_client(None)
    mem = InMemoryArgoCDClient()
    app_reconciler.set_argocd_client(mem)
    try:
        app = _make_app(db_session, tenant, status=AppStatus.RUNNING)
        spec = app_reconciler.spec_for(db_session, app)
        # Observed in the wild: Application Synced/Progressing, no error condition,
        # but pods are all Pending (node capacity full) -> old logic never demoted.
        mem.applications[spec.name] = ActualApplication(
            name=spec.name, image=spec.image, replicas=int(spec.replicas),
            values=dict(spec.values), sync_status="Synced",
            health_status="Progressing", error="",
        )
        _use_ops(monkeypatch, _FakeOps(pods=PENDING_CAPACITY, ready=0))
        summary = app_deploy_sync.run_once(db_session)
        db_session.refresh(app)
        assert app.status == AppStatus.ERROR
        assert summary["errored"] >= 1
        assert "app.status_error" in {a.action for a in _audits(db_session, app.id)}
    finally:
        app_reconciler.set_argocd_client(None)
