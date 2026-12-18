"""WORKPKG-DD1 測試：deploy_stalled ``pods: []`` 與 terminal PodNotFoundError 双謎團。

根因（集群＋audit DB 實測，詳見 docs/WORKPKG-DD1.md）：app 的影像是 tenant 自建
映像（``tenants/t-<id>/app@sha256:…``），但 VAP ``tenant-image-source`` 用 namespace
label ``platform.hwyuan.uk/tenant=<username>``（無 ``t-`` 前綴）拼期望路徑 → pod 建立
被拒（ReplicaFailure／FailedCreate），pod 從未出現。因此：

1. ``app.deploy_stalled`` 的 ``pods: []`` 是忠實的（應用 pod 真的不存在），但缺
   原因——DD1 補 Deployment 的 ReplicaFailure 原因（``app_workload_failure_reason``
   ／``_workload_failure``），audit detail 多一個 ``workload_failure`` 鍵。
2. terminal ``PodNotFoundError``（404）分類正確（CW1 的 409 只覆蓋「pod 存在但非
   Running）；但舊訊息「候選 {len(pods)}」算的是 namespace 全部 pod（實測被算進
   其他應用的 nginx pod），誤導「應用有 pod 只是非 Running」——DD1 改為明說
   「符合本應用的候選 0 個」。

全部離線（FakeRunner／SimpleNamespace／in-memory SQLite），零集群呼叫。
"""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from app.jobs import app_deploy_sync
from app.models import AppStatus, AuditLog
from app.services.app_reconciler import ActualApplication
from app.services.k8s_app_ops import KubectlAppOps, MockAppOps
from app.services.k8s_exec_real import (
    KubernetesExecClient,
    PodInfo,
    PodNotFoundError,
)

ECR = "175827184138.dkr.ecr.us-west-2.amazonaws.com"
ECR_REF = f"{ECR}/tenants/t-alice/app@sha256:{'b' * 64}"
INSTANCE = "app.kubernetes.io/instance"

# 實測：deployment ReplicaFailure condition 的 message 原文（含 VAP 拒絕原因）
DENIED_MESSAGE = (
    'pods "t-alice--app-7d54d76bdc-4xhqw" is forbidden: ValidatingAdmissionPolicy '
    "'tenant-image-source' with binding 'tenant-image-source' denied request: "
    "映像必須來自平台快取或自己租戶的 repo，且以 digest 參照"
)


def _app_stub(app_id="app-1", name="app", tenant_id="alice"):
    return SimpleNamespace(
        id=app_id,
        name=name,
        tenant=SimpleNamespace(username=tenant_id, namespace=f"t-{tenant_id}"),
    )


def _deployments_json(*, replica_failure: bool = True, instance: str = "alice--app"):
    conditions = [
        {"type": "Progressing", "status": "True", "reason": "NewReplicaSetCreated"},
        {"type": "Available", "status": "False", "reason": "MinimumReplicasUnavailable"},
    ]
    if replica_failure:
        conditions.append(
            {
                "type": "ReplicaFailure",
                "status": "True",
                "reason": "FailedCreate",
                "message": DENIED_MESSAGE,
            }
        )
    return json.dumps(
        {
            "items": [
                {
                    "metadata": {"name": "alice--app", "labels": {INSTANCE: instance}},
                    "status": {"conditions": conditions},
                }
            ]
        }
    )


def _runner(stdout: str, rc: int = 0):
    def runner(argv, timeout_s=150, input_text=None):
        return {"rc": rc, "stdout": stdout, "stderr": "" if rc == 0 else "connection refused"}

    return runner


def _exec_app(name="app"):
    return SimpleNamespace(
        id="app-1",
        name=name,
        tenant_id="t-alice",
        tenant=SimpleNamespace(username="alice", namespace="t-alice"),
    )


# ---------------------------------------------------------------------------
# 1) app_workload_failure_reason：pods 空時給得出「為什麼沒有 pod」
# ---------------------------------------------------------------------------


def test_workload_failure_reason_reads_replica_failure():
    """ReplicaFailure=True/FailedCreate → 回 reason＋message（含 VAP 拒絕原文）。"""
    ops = KubectlAppOps(runner=_runner(_deployments_json()))
    reason = ops.app_workload_failure_reason(_app_stub(), "t-alice")
    assert reason is not None
    assert reason.startswith("FailedCreate: ")
    assert "tenant-image-source" in reason
    assert "denied request" in reason


def test_workload_failure_reason_none_when_no_replica_failure():
    """deployment 存在但無 ReplicaFailure（如單純 Pending）→ None。"""
    ops = KubectlAppOps(runner=_runner(_deployments_json(replica_failure=False)))
    assert ops.app_workload_failure_reason(_app_stub(), "t-alice") is None


def test_workload_failure_reason_none_when_missing_or_kubectl_fail():
    ops = KubectlAppOps(runner=_runner('{"items":[]}'))
    assert ops.app_workload_failure_reason(_app_stub(), "t-alice") is None
    failing = KubectlAppOps(runner=_runner("", rc=1))
    assert failing.app_workload_failure_reason(_app_stub(), "t-alice") is None


def test_mock_app_workload_failure_reason():
    mock = MockAppOps()
    assert mock.app_workload_failure_reason(_app_stub(), "t-alice") is None
    assert ("app_workload_failure_reason", "app-1", "t-alice") in mock.calls


# ---------------------------------------------------------------------------
# 2) deploy_stalled audit：pods 空時帶 workload_failure；有 pods 時不問
# ---------------------------------------------------------------------------

SUMMARY_KEYS = {
    "checked": 0,
    "mirrored": 0,
    "applied": 0,
    "running": 0,
    "errored": 0,
    "stalled": 0,
    "errors": [],
}


def _progressing() -> ActualApplication:
    return ActualApplication(
        name="app-x",
        image=ECR_REF,
        replicas=1,
        values={},
        sync_status="Synced",
        health_status="Progressing",
        error="",
    )


def _make_stalled_app(db_session, tenant):
    from tests.test_workpkg_bo1 import _make_app

    return _make_app(
        db_session,
        tenant,
        name="app",
        image=ECR_REF,
        status=AppStatus.CREATING,
        subdomain="app-alice.apps.hwyuan.uk",
    )


def test_stalled_audit_adds_workload_failure_when_no_pods(db_session, tenant, monkeypatch):
    """DD1 實測情境：pod 從未建立（VAP 拒）→ audit detail 含 workload_failure。"""
    monkeypatch.setattr(app_deploy_sync, "_stall_notified", {})
    monkeypatch.setattr(app_deploy_sync, "_live_ready", lambda app: False)
    monkeypatch.setattr(app_deploy_sync, "_pod_diagnostics", lambda app: [])
    monkeypatch.setattr(
        app_deploy_sync,
        "_workload_failure",
        lambda app: f"FailedCreate: {DENIED_MESSAGE}",
    )
    app = _make_stalled_app(db_session, tenant)
    summary = dict(SUMMARY_KEYS)
    changed = app_deploy_sync._writeback(db_session, app, _progressing(), summary)
    assert changed is False
    assert summary["stalled"] == 1
    logs = db_session.query(AuditLog).filter(AuditLog.target == app.id).all()
    assert len(logs) == 1
    detail = logs[0].detail
    assert detail["pods"] == []
    assert "FailedCreate" in detail["workload_failure"]
    assert "tenant-image-source" in detail["workload_failure"]


def test_stalled_audit_omits_workload_failure_when_pods_exist(db_session, tenant, monkeypatch):
    """pods 存在（如 CrashLoop）→ pod 診斷已夠，不問 workload 原因。"""
    monkeypatch.setattr(app_deploy_sync, "_stall_notified", {})
    monkeypatch.setattr(app_deploy_sync, "_live_ready", lambda app: False)
    monkeypatch.setattr(
        app_deploy_sync,
        "_pod_diagnostics",
        lambda app: [{"name": "t-alice--app-1", "phase": "Pending"}],
    )

    def _boom(app):
        raise AssertionError("pods 存在時不應呼叫 _workload_failure")

    monkeypatch.setattr(app_deploy_sync, "_workload_failure", _boom)
    app = _make_stalled_app(db_session, tenant)
    summary = dict(SUMMARY_KEYS)
    app_deploy_sync._writeback(db_session, app, _progressing(), summary)
    logs = db_session.query(AuditLog).filter(AuditLog.target == app.id).all()
    assert logs[0].detail["pods"][0]["phase"] == "Pending"
    assert "workload_failure" not in logs[0].detail


def test_workload_failure_best_effort_on_exception(monkeypatch):
    """_workload_failure 任何異常 → None（不中斷 audit）。"""
    import app.services.k8s_app_ops as k8s_app_ops

    class _Boom:
        implements_real_ops = True

        def app_workload_failure_reason(self, app, namespace):
            raise RuntimeError("kubectl 炸了")

    monkeypatch.setattr(k8s_app_ops, "get_app_ops", lambda: _Boom())
    assert app_deploy_sync._workload_failure(_exec_app()) is None


# ---------------------------------------------------------------------------
# 3) terminal PodNotFoundError 訊息：不再誤導（DD1 核心修正）
# ---------------------------------------------------------------------------


def test_pod_not_found_message_no_longer_counts_namespace_pods():
    """DD1 實測情境：namespace 內唯一的 pod 是其他應用（nginx）的 →
    訊息明說「符合本應用的候選 0 個」，不再是曖昧的「候選 1 個」。"""

    async def pod_lister(namespace):
        return [PodInfo(name="t-alice--nginx-6f8876d754-sxgtn", phase="Running")]

    async def ws_opener(*args, **kwargs):
        raise AssertionError("不應該開啟 session")

    client = KubernetesExecClient(pod_lister=pod_lister, ws_opener=ws_opener)
    with pytest.raises(PodNotFoundError) as excinfo:
        asyncio.run(client.open_session(_exec_app(), command=["sh"]))
    msg = str(excinfo.value)
    assert "符合本應用的候選 0 個" in msg
    assert "namespace 內另外的 1 個 pod 均不符本應用" in msg
    assert "候選 1 個" not in msg  # 舊的曖昧字樣消失


def test_pod_not_found_message_empty_namespace():
    async def pod_lister(namespace):
        return []

    async def ws_opener(*args, **kwargs):
        raise AssertionError("不應該開啟 session")

    client = KubernetesExecClient(pod_lister=pod_lister, ws_opener=ws_opener)
    with pytest.raises(PodNotFoundError) as excinfo:
        asyncio.run(client.open_session(_exec_app(), command=["sh"]))
    assert "namespace 內沒有任何 pod" in str(excinfo.value)


def test_pod_not_ready_still_raises_not_found_error_distinct():
    """CW1 分流不變：pod 存在但非 Running → PodNotReadyError（409），不是 NotFound。"""
    from app.services.k8s_exec_real import PodNotReadyError

    async def pod_lister(namespace):
        return [
            PodInfo(
                name="t-alice--app-6c569f7977-49lcs",
                phase="Pending",
                labels={INSTANCE: "alice--app"},
            )
        ]

    async def ws_opener(*args, **kwargs):
        raise AssertionError("不應該開啟 session")

    client = KubernetesExecClient(pod_lister=pod_lister, ws_opener=ws_opener)
    with pytest.raises(PodNotReadyError):
        asyncio.run(client.open_session(_exec_app(), command=["sh"]))