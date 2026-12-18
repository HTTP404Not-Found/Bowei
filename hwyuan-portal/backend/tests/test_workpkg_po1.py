"""工作包 PO1：用戶刪 app 時強制清除整個 pod（force delete，含 Terminating 殘留）。

離線策略（與既有工作包一致）：
- ``KubectlAppOps.force_delete_app_pods`` 用 fake runner（argv 逐字比對＋預置回應），不打真集群；
- router ``delete_app`` 用 monkeypatch ``k8s_app_ops.get_app_ops`` 注入 fake ops，
  驗證 mock 下也会呼叫 ``force_delete_app_pods`` 並寫 audit ``app.pods_force_cleaned``；
- 失敗路徑（ops 擲例外）→ 仍回 204、改寫 audit ``app.pods_force_clean_failed``。
"""
import json

import pytest

from app.models import App, AuditLog
from app.services import k8s_app_ops
from app.services.k8s_app_ops import (
    APP_ID_LABEL,
    AppOpsError,
    KubectlAppOps,
    MockAppOps,
    build_force_delete_app_pods_command,
    build_get_pods_command,
)

HDRS = {"X-Test-Sub": "test-sub-alice"}


def _pods_payload(app_id: str, app_name: str, extra=None) -> dict:
    items = [
        {
            "metadata": {"name": f"{app_name}-abc123", "labels": {APP_ID_LABEL: app_id}},
            "status": {"phase": "Running"},
        },
        {
            # 卡 Terminating 的殘留 pod（foregroundDeletion finalizer）——同样要清。
            "metadata": {"name": f"{app_name}-def456", "labels": {APP_ID_LABEL: app_id}},
            "status": {"phase": "Terminating"},
        },
    ]
    if extra:
        items.extend(extra)
    return {"items": items}


def _make_runner(payload: dict, delete_rc: int = 0):
    calls: list[list[str]] = []

    def runner(argv, *args, **kwargs):
        calls.append(list(argv))
        if "get" in argv and "pods" in argv:
            return {"rc": 0, "stdout": json.dumps(payload), "stderr": ""}
        if "delete" in argv:
            return {"rc": delete_rc, "stdout": "deleted", "stderr": ""}
        return {"rc": 1, "stdout": "", "stderr": "unexpected argv"}

    return runner, calls


# ---------------------------------------------------------------------------
# ops 層（fake runner，不打集群）
# ---------------------------------------------------------------------------


def test_force_delete_app_pods_verbatim_argv():
    app = App(id="app-1", name="po1app")
    runner, calls = _make_runner(_pods_payload("app-1", "po1app"))
    ops = KubectlAppOps(runner=runner)
    out = ops.force_delete_app_pods(app, "t-po1")
    assert out == {
        "deleted": ["po1app-abc123", "po1app-def456"],
        "namespace": "t-po1",
        "mock": False,
    }
    assert calls[0] == build_get_pods_command("t-po1")
    assert calls[-1] == build_force_delete_app_pods_command(
        ["po1app-abc123", "po1app-def456"], "t-po1"
    )
    # 关键 flags 逐字断言：--force --grace-period=0 --wait=false
    argv = calls[-1]
    assert "--force" in argv and "--grace-period=0" in argv and "--wait=false" in argv


def test_force_delete_app_pods_filters_foreign_pods():
    # 其他應用的 pod（別個 app-id label）不得被清掉。
    app = App(id="app-1", name="po1app")
    foreign = {
        "metadata": {"name": "other-app-pod", "labels": {APP_ID_LABEL: "someone-else"}},
        "status": {"phase": "Running"},
    }
    runner, calls = _make_runner(_pods_payload("app-1", "po1app", extra=[foreign]))
    ops = KubectlAppOps(runner=runner)
    out = ops.force_delete_app_pods(app, "t-po1")
    assert out["deleted"] == ["po1app-abc123", "po1app-def456"]
    assert "other-app-pod" not in calls[-1]


def test_force_delete_app_pods_no_pods_no_delete_issued():
    app = App(id="app-1", name="po1app")
    runner, calls = _make_runner({"items": []})
    ops = KubectlAppOps(runner=runner)
    out = ops.force_delete_app_pods(app, "t-po1")
    assert out == {"deleted": [], "namespace": "t-po1", "mock": False}
    assert not any("delete" in c for c in calls)


def test_force_delete_app_pods_kubectl_failure_raises_appopserror():
    app = App(id="app-1", name="po1app")
    runner, _ = _make_runner(_pods_payload("app-1", "po1app"), delete_rc=1)
    ops = KubectlAppOps(runner=runner)
    with pytest.raises(AppOpsError):
        ops.force_delete_app_pods(app, "t-po1")


def test_mock_force_delete_app_pods_skeleton():
    ops = MockAppOps()
    app = App(id="app-1", name="po1app")
    out = ops.force_delete_app_pods(app, "t-po1")
    assert out == {"deleted": [], "namespace": "t-po1", "mock": True}
    assert ("force_delete_app_pods", "app-1", "t-po1") in ops.calls


# ---------------------------------------------------------------------------
# router 層：DELETE /v1/apps/{id} 會呼叫 force_delete_app_pods
# ---------------------------------------------------------------------------


def _create_app(client, name="po1app"):
    r = client.post(
        "/v1/apps",
        json={"name": name, "image": "nginx:latest", "replicas": 1, "cpu_millicores": 250, "memory_mb": 256},
        headers=HDRS,
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


class _RecordingOps:
    """記錄 force_delete_app_pods 呼叫的 fake ops（mock 骨架路徑用）。"""

    implements_real_ops = False

    def __init__(self, fail: bool = False):
        self.fail = fail
        self.calls: list[tuple] = []

    def force_delete_app_pods(self, app, namespace):
        self.calls.append((app.id, namespace))
        if self.fail:
            raise AppOpsError("kubectl 結束碼 1：fake failure")
        return {"deleted": ["po1app-abc123"], "namespace": namespace, "mock": True}


@pytest.fixture
def recording_ops(monkeypatch):
    ops = _RecordingOps()
    monkeypatch.setattr(k8s_app_ops, "get_app_ops", lambda: ops)
    monkeypatch.setattr("app.services.k8s_exec_real.resolve_namespace", lambda app: "t-po1")
    return ops


def test_router_delete_app_calls_force_delete_and_writes_audit(
    client, db_session, tenant, recording_ops
):
    app_id = _create_app(client)
    r = client.delete(f"/v1/apps/{app_id}", headers=HDRS)
    assert r.status_code == 204
    # mock（骨架）路徑下也会呼叫 force_delete_app_pods
    assert recording_ops.calls == [(app_id, "t-po1")]
    db_session.expire_all()
    audit = (
        db_session.query(AuditLog)
        .filter(AuditLog.action == "app.pods_force_cleaned", AuditLog.target == app_id)
        .one_or_none()
    )
    assert audit is not None
    assert audit.detail["namespace"] == "t-po1"
    assert audit.detail["count"] == 1
    assert audit.detail["pods"] == ["po1app-abc123"]


def test_router_delete_app_force_clean_failure_still_204_and_audits(
    client, db_session, tenant, monkeypatch
):
    ops = _RecordingOps(fail=True)
    monkeypatch.setattr(k8s_app_ops, "get_app_ops", lambda: ops)
    monkeypatch.setattr("app.services.k8s_exec_real.resolve_namespace", lambda app: "t-po1")
    app_id = _create_app(client)
    r = client.delete(f"/v1/apps/{app_id}", headers=HDRS)
    assert r.status_code == 204  # best-effort：清理失敗不中斷刪除回應
    db_session.expire_all()
    audit = (
        db_session.query(AuditLog)
        .filter(AuditLog.action == "app.pods_force_clean_failed", AuditLog.target == app_id)
        .one_or_none()
    )
    assert audit is not None and "fake failure" in audit.detail["error"]


def test_router_delete_app_default_mock_backend_calls_ops(client, db_session, tenant):
    # 不 monkeypatch：預設 MockAppOps 骨架路徑——delete_app 仍呼叫
    # force_delete_app_pods 並寫 app.pods_force_cleaned（count=0）。
    from app.services.k8s_app_ops import _app_ops_singleton  # noqa: F401 (確認模組可 import)

    app_id = _create_app(client)
    r = client.delete(f"/v1/apps/{app_id}", headers=HDRS)
    assert r.status_code == 204
    db_session.expire_all()
    audit = (
        db_session.query(AuditLog)
        .filter(AuditLog.action == "app.pods_force_cleaned", AuditLog.target == app_id)
        .one_or_none()
    )
    assert audit is not None
    assert audit.detail["count"] == 0 and audit.detail["pods"] == []