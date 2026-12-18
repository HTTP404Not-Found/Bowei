"""WORKPKG-PN1：殭屍／舊 Pod 清理測試（service 規則＋admin endpoint）。

service 測試以 fake runner 餵 `kubectl get pods -A -o json` 的 JSON，不打真集群；
endpoint 測試沿用 test_admin_ops.py 的 operator override 模式（403／audit）。
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from app.auth import get_principal
from app.models import AuditLog
from app.schemas import Principal
from app.services import pod_cleanup
from app.services.cluster_executor import ClusterCommandError

OPERATOR = Principal(sub="test-sub-op", username="op", groups=["operators"])
NOW = datetime(2026, 12, 18, 12, 0, 0, tzinfo=timezone.utc)


def _ts(age_s: int) -> str:
    return (NOW - timedelta(seconds=age_s)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _pod(ns: str, name: str, *, phase: str = "Running", age_s: int = 7200,
         owner=None, deletion_age_s: int | None = None, node: str = "node-1") -> dict:
    obj: dict = {
        "metadata": {"name": name, "namespace": ns,
                     "creationTimestamp": _ts(age_s)},
        "spec": {"nodeName": node},
        "status": {"phase": phase},
    }
    if owner is not None:
        obj["metadata"]["ownerReferences"] = [owner]
    if deletion_age_s is not None:
        obj["metadata"]["deletionTimestamp"] = _ts(deletion_age_s)
    return obj


def _job(ns: str, name: str, *, failed: int, age_s: int) -> dict:
    return {
        "metadata": {"name": name, "namespace": ns,
                     "creationTimestamp": _ts(age_s)},
        "status": {"failed": failed},
    }


class FakeRunner:
    """依 argv 回假 kubectl 輸出；owners 以 (plural, ns, name) 鍵控制存在性。"""

    def __init__(self, pods_items: list[dict], *, jobs: list[dict] | None = [],
                 owners: dict[tuple[str, str, str], str] | None = None):
        self.pods_doc = json.dumps({"items": pods_items})
        self.jobs_doc = json.dumps({"items": jobs}) if jobs is not None else None
        self.owners = owners or {}
        self.delete_calls: list[list[str]] = []

    def __call__(self, argv):
        if argv[:2] == ["kubectl", "get"] and "-A" in argv:
            if argv[2] == "pods":
                return self.pods_doc
            if self.jobs_doc is None:
                raise ClusterCommandError("Forbidden: cannot list jobs")
            return self.jobs_doc
        if argv[:2] == ["kubectl", "get"]:
            plural, oname = argv[2], argv[3]
            ns = argv[argv.index("-n") + 1]
            state = self.owners.get((plural, ns, oname), "notfound")
            if state == "ok":
                return f"{plural}.apps/{oname}"
            if state == "forbidden":
                raise ClusterCommandError("Forbidden: cannot get owner")
            raise ClusterCommandError(f'Error from server (NotFound): {plural} "{oname}" not found')
        if argv[:2] == ["kubectl", "delete"]:
            self.delete_calls.append(argv)
            return "deleted"
        raise AssertionError(f"unexpected argv: {argv}")


# ---------------------------------------------------------------------------
# service 層：四條候選規則（只這些，不擴大）
# ---------------------------------------------------------------------------


def _candidates(runner: FakeRunner, **kw) -> list[dict]:
    cands, _errors = pod_cleanup.list_cleanup_candidates(runner, now=NOW, **kw)
    return cands


def test_failed_and_succeeded_pods_over_1h_are_candidates():
    runner = FakeRunner([
        _pod("t-alice", "old-failed", phase="Failed", age_s=7200),
        _pod("t-bob", "old-done", phase="Succeeded", age_s=3601),
    ])
    cands = _candidates(runner)
    reasons = {(c["ns"], c["name"], c["reason"]) for c in cands}
    assert ("t-alice", "old-failed", "failed_pod") in reasons
    assert ("t-bob", "old-done", "succeeded_pod") in reasons
    assert all(c["age"] >= 3600 for c in cands)


def test_young_pods_and_system_namespaces_are_excluded():
    runner = FakeRunner([
        _pod("t-alice", "young-failed", phase="Failed", age_s=1800),
        _pod("kube-system", "old-failed", phase="Failed", age_s=99999),
        _pod("default", "old-failed", phase="Failed", age_s=99999),
    ])
    cands = _candidates(runner)
    assert [c["name"] for c in cands] == ["old-failed"]
    assert cands[0]["ns"] == "default"  # 非系統 ns 的舊 Failed Pod 仍算


def test_orphan_pod_requires_owner_not_found():
    runner = FakeRunner(
        [
            _pod("t-alice", "orphan", phase="Running", age_s=7200,
                 owner={"kind": "Job", "name": "web-abc", "uid": "u1"}),
            _pod("t-alice", "owned", phase="Running", age_s=7200,
                 owner={"kind": "Job", "name": "web-xyz", "uid": "u2"}),
            _pod("t-alice", "forbidden-owner", phase="Running", age_s=7200,
                 owner={"kind": "Job", "name": "web-qrs", "uid": "u3"}),
        ],
        owners={("jobs", "t-alice", "web-xyz"): "ok",
                ("jobs", "t-alice", "web-qrs"): "forbidden"},
        jobs=None,  # jobs 清單 unavailable → 只記 errors，不影響孤兒判定
    )
    cands, errors = pod_cleanup.list_cleanup_candidates(runner, now=NOW)
    orphan = [c for c in cands if c["reason"] == "orphan_pod"]
    assert [(c["ns"], c["name"]) for c in orphan] == [("t-alice", "orphan")]
    # Forbidden 的 owner 無法確認 → 跳過並記 errors（絕不誤刪）
    assert any("孤兒檢查跳過" in e for e in errors)


def test_stuck_terminating_over_10min_is_candidate_with_force_delete():
    runner = FakeRunner([
        _pod("t-alice", "stuck", phase="Running", age_s=7200, deletion_age_s=660),
        _pod("t-bob", "recent-terminating", phase="Running", age_s=7200,
             deletion_age_s=120),  # 未滿 10 分鐘 → 不算
    ])
    cands = _candidates(runner)
    stuck = [c for c in cands if c["reason"] == "stuck_terminating"]
    assert [(c["ns"], c["name"]) for c in stuck] == [("t-alice", "stuck")]

    out = pod_cleanup.run_cleanup(dry_run=False, runner=runner, now=NOW)
    assert out["deleted"][0]["status"] == "deleted"
    argv = runner.delete_calls[0]
    assert argv[:4] == ["kubectl", "delete", "pod", "stuck"]
    assert "--force" in argv and "--grace-period=0" in argv


def test_normal_failed_pod_deleted_without_force():
    runner = FakeRunner([_pod("t-alice", "old-failed", phase="Failed", age_s=7200)])
    out = pod_cleanup.run_cleanup(dry_run=False, runner=runner, now=NOW)
    assert out["deleted"][0]["status"] == "deleted"
    argv = runner.delete_calls[0]
    assert "--force" not in argv
    assert argv == ["kubectl", "delete", "pod", "old-failed", "-n", "t-alice",
                    "--wait=false"]


def test_failed_job_over_1h_is_optional_candidate():
    runner = FakeRunner(
        [_pod("t-alice", "p1", phase="Failed", age_s=7200)],
        jobs=[_job("t-alice", "broken", failed=2, age_s=7200),
              _job("t-alice", "young-failed", failed=1, age_s=600),
              _job("t-bob", "ok", failed=0, age_s=99999)],
    )
    cands = _candidates(runner)
    jobs = [c for c in cands if c["reason"] == "failed_job"]
    assert [(c["ns"], c["name"]) for c in jobs] == [("t-alice", "broken")]
    assert jobs[0]["kind"] == "job"

    # 關掉可選規則 → 只剩 pod 候選
    cands2 = _candidates(runner, include_failed_jobs=False)
    assert not [c for c in cands2 if c["reason"] == "failed_job"]

    # jobs 清單 unavailable → 只記 errors，不中斷（pod 候選仍在）
    runner2 = FakeRunner([_pod("t-alice", "p1", phase="Failed", age_s=7200)],
                         jobs=None)
    cands3, errors3 = pod_cleanup.list_cleanup_candidates(runner2, now=NOW)
    assert [c["name"] for c in cands3] == ["p1"]
    assert any("get jobs" in e for e in errors3)


def test_delete_failure_is_recorded_and_does_not_abort():
    class FailingDelete(FakeRunner):
        def __call__(self, argv):
            if argv[:2] == ["kubectl", "delete"]:
                raise ClusterCommandError("Forbidden: cannot delete pods")
            return super().__call__(argv)

    runner = FailingDelete([
        _pod("t-alice", "p1", phase="Failed", age_s=7200),
        _pod("t-bob", "p2", phase="Failed", age_s=7200),
    ])
    out = pod_cleanup.run_cleanup(dry_run=False, runner=runner, now=NOW)
    assert len(out["deleted"]) == 2
    assert all(d["status"] == "failed" for d in out["deleted"])
    assert all("Forbidden" in (d["error"] or "") for d in out["deleted"])


def test_run_cleanup_dry_run_deletes_nothing():
    runner = FakeRunner([_pod("t-alice", "p1", phase="Failed", age_s=7200)])
    out = pod_cleanup.run_cleanup(dry_run=True, runner=runner, now=NOW)
    assert out["dry_run"] is True
    assert len(out["candidates"]) == 1
    assert out["deleted"] == []
    assert runner.delete_calls == []


# ---------------------------------------------------------------------------
# admin endpoint：403／dry-run 預設／audit／502
# ---------------------------------------------------------------------------


def _as_operator(client):
    from app.main import app as fastapi_app
    fastapi_app.dependency_overrides[get_principal] = lambda: OPERATOR


def _teardown_operator(client):
    from app.main import app as fastapi_app
    fastapi_app.dependency_overrides.pop(get_principal, None)


def test_cleanup_requires_operator(client):
    resp = client.post(
        "/v1/admin/cleanup", json={"dry_run": True},
        headers={"X-Test-Sub": "test-sub-alice"},  # 非 operators → 403
    )
    assert resp.status_code == 403


def test_cleanup_dry_run_default_true_and_writes_audit(client, db_session, monkeypatch):
    _as_operator(client)
    try:
        calls: dict = {}

        def fake_run(**kwargs):
            calls.update(kwargs)
            return {
                "dry_run": kwargs.get("dry_run", True),
                "candidates": [{"ns": "t-alice", "name": "p1", "kind": "pod",
                                "reason": "failed_pod", "age": 7200}],
                "deleted": [],
                "errors": [],
            }

        monkeypatch.setattr("app.routers.admin.run_cleanup", fake_run)
        resp = client.post("/v1/admin/cleanup", json={})  # 空 body → 預設 dry_run
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["dry_run"] is True
        assert calls["dry_run"] is True  # 未 explicit false → 不實刪
        assert len(body["candidates"]) == 1
        logs = db_session.query(AuditLog).filter(
            AuditLog.action == "admin.cleanup").all()
        assert len(logs) == 1
        assert logs[0].actor == OPERATOR.sub
        assert logs[0].detail["dry_run"] is True
        assert logs[0].detail["candidate_count"] == 1
    finally:
        _teardown_operator(client)


def test_cleanup_execute_reports_per_item_status(client, db_session, monkeypatch):
    _as_operator(client)
    try:
        def fake_run(**kwargs):
            return {
                "dry_run": kwargs.get("dry_run"),
                "candidates": [{"ns": "t-alice", "name": "p1", "kind": "pod",
                                "reason": "failed_pod", "age": 7200}],
                "deleted": [{"ns": "t-alice", "name": "p1", "kind": "pod",
                             "reason": "failed_pod", "status": "deleted",
                             "error": None}],
                "errors": [],
            }

        monkeypatch.setattr("app.routers.admin.run_cleanup", fake_run)
        resp = client.post("/v1/admin/cleanup", json={"dry_run": False})
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["dry_run"] is False
        assert body["deleted"][0]["status"] == "deleted"
        logs = db_session.query(AuditLog).filter(
            AuditLog.action == "admin.cleanup").all()
        assert len(logs) == 1
        assert logs[0].detail["deleted_count"] == 1
    finally:
        _teardown_operator(client)


def test_cleanup_cluster_error_maps_to_502(client, monkeypatch):
    _as_operator(client)
    try:
        def boom(**kwargs):
            raise ClusterCommandError("kubectl exit code 1: connection refused")

        monkeypatch.setattr("app.routers.admin.run_cleanup", boom)
        resp = client.post("/v1/admin/cleanup", json={"dry_run": True})
        assert resp.status_code == 502
    finally:
        _teardown_operator(client)


# ---------------------------------------------------------------------------
# jobs 模組：--once 單輪（CronJob 路徑）
# ---------------------------------------------------------------------------


def test_job_once_exit_0_on_success_and_1_on_cluster_error(monkeypatch):
    from app.jobs import pod_cleanup as job

    monkeypatch.setattr(
        job, "run_cleanup",
        lambda **kw: {"dry_run": kw.get("dry_run"), "candidates": [],
                      "deleted": [], "errors": []},
    )
    assert job.main(["--once"]) == 0

    def boom(**kwargs):
        raise ClusterCommandError("kubectl not found")

    monkeypatch.setattr(job, "run_cleanup", boom)
    assert job.main(["--once"]) == 1  # 單輪失敗 → exit 1（CronJob backoff／告警）