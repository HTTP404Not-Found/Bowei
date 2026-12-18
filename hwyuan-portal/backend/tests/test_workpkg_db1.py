"""工作包 DB1：pod 刪除端點測試（GET /v1/apps/{id}/pods、DELETE /v1/apps/{id}/pods/{pod}）。

離線策略（與既有工作包一致）：
- ``KubectlAppOps.delete_pod`` 用 fake runner（argv 逐字比對＋預置回應），不打真集群；
- router 端點用 monkeypatch ``k8s_app_ops.get_app_ops`` 注入 fake ops；
- mock backend 走骨架路徑（GET 回空列表、DELETE 回 mock=true 並寫 audit）。
"""
import json

import pytest

from app.services.tenants import create_tenant

from app.models import App, AuditLog
from app.services import k8s_app_ops
from app.services.k8s_app_ops import (
    APP_ID_LABEL,
    AppOpsError,
    KubectlAppOps,
    MockAppOps,
    PodNotFoundError,
    build_delete_pod_command,
    build_get_pods_command,
)

HDRS = {"X-Test-Sub": "test-sub-alice"}
HDRS_BOB = {"X-Test-Sub": "db1-sub-bob"}


def _pods_payload(app_id: str, app_name: str, extra=None) -> dict:
    items = [
        {
            "metadata": {"name": f"{app_name}-abc123", "labels": {APP_ID_LABEL: app_id}},
            "spec": {"nodeName": "node-1"},
            "status": {
                "phase": "Running",
                "containerStatuses": [{"restartCount": 0, "state": {"running": {}}}],
            },
        }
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


def test_delete_pod_owned_verbatim_argv():
    app = App(id="app-1", name="db1app")
    runner, calls = _make_runner(_pods_payload("app-1", "db1app"))
    ops = KubectlAppOps(runner=runner)
    out = ops.delete_pod(app, "t-db1", "db1app-abc123")
    assert out == {"deleted": "db1app-abc123", "namespace": "t-db1", "mock": False}
    assert calls[0] == build_get_pods_command("t-db1")
    assert calls[-1] == build_delete_pod_command("db1app-abc123", "t-db1")


def test_delete_pod_not_owned_raises_and_no_delete_issued():
    app = App(id="app-1", name="db1app")
    foreign = {
        "metadata": {"name": "other-pod", "labels": {APP_ID_LABEL: "someone-else"}},
        "status": {"phase": "Running"},
    }
    runner, calls = _make_runner(_pods_payload("app-1", "db1app", extra=[foreign]))
    ops = KubectlAppOps(runner=runner)
    with pytest.raises(PodNotFoundError):
        ops.delete_pod(app, "t-db1", "other-pod")
    assert not any("delete" in c for c in calls)


def test_delete_pod_name_fallback_allowed():
    # 無 app-id label、但 name == app.name（filter_app_pods 第二段 fallback）→ 允许删。
    app = App(id="app-1", name="db1app")
    pod = {"metadata": {"name": "db1app"}, "status": {"phase": "Pending"}}
    runner, calls = _make_runner({"items": [pod]})
    ops = KubectlAppOps(runner=runner)
    out = ops.delete_pod(app, "t-db1", "db1app")
    assert out["deleted"] == "db1app"
    assert calls[-1] == build_delete_pod_command("db1app", "t-db1")


def test_delete_pod_kubectl_failure_raises_appopserror():
    app = App(id="app-1", name="db1app")
    runner, _ = _make_runner(_pods_payload("app-1", "db1app"), delete_rc=1)
    ops = KubectlAppOps(runner=runner)
    with pytest.raises(AppOpsError):
        ops.delete_pod(app, "t-db1", "db1app-abc123")


def test_mock_delete_pod_skeleton():
    ops = MockAppOps()
    app = App(id="app-1", name="db1app")
    out = ops.delete_pod(app, "t-db1", "p1")
    assert out == {"deleted": "p1", "namespace": "t-db1", "mock": True}
    assert ("delete_pod", "app-1", "t-db1", "p1") in ops.calls


# ---------------------------------------------------------------------------
# router 層（mock backend 骨架路徑）
# ---------------------------------------------------------------------------


def _create_app(client, name="db1app"):
    r = client.post(
        "/v1/apps",
        json={"name": name, "image": "nginx:latest", "replicas": 1, "cpu_millicores": 250, "memory_mb": 256},
        headers=HDRS,
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_router_list_pods_mock_empty(client, tenant):
    app_id = _create_app(client)
    r = client.get(f"/v1/apps/{app_id}/pods", headers=HDRS)
    assert r.status_code == 200
    assert r.json() == []


def test_router_delete_pod_mock_writes_audit(client, db_session, tenant):
    app_id = _create_app(client)
    r = client.delete(f"/v1/apps/{app_id}/pods/any-pod", headers=HDRS)
    assert r.status_code == 200
    body = r.json()
    assert body["mock"] is True and body["deleted"] is True and body["pod"] == "any-pod"
    db_session.expire_all()
    audit = (
        db_session.query(AuditLog)
        .filter(AuditLog.action == "app.delete_pod", AuditLog.target == app_id)
        .one_or_none()
    )
    assert audit is not None and audit.detail.get("mock") is True


def test_router_pod_endpoints_404_for_missing_or_foreign_app(client, tenant, db_session):
    app_id = _create_app(client)
    # 不存在的 app → 404
    assert client.get("/v1/apps/no-such-app/pods", headers=HDRS).status_code == 404
    assert client.delete("/v1/apps/no-such-app/pods/p1", headers=HDRS).status_code == 404
    # 其他租户（bob）看 alice 的 app → 404（租戶範圍檢查）
    create_tenant(db_session, "bob", cognito_sub="db1-sub-bob")
    assert client.get(f"/v1/apps/{app_id}/pods", headers=HDRS_BOB).status_code == 404
    assert client.delete(f"/v1/apps/{app_id}/pods/p1", headers=HDRS_BOB).status_code == 404


# ---------------------------------------------------------------------------
# router 層（fake real ops：200／404／502 映射）
# ---------------------------------------------------------------------------


class _FakeOps:
    implements_real_ops = True

    def app_pod_diagnostics(self, app, namespace):
        return [{"name": "p1", "phase": "Running", "node": "n1", "restarts": 0}]

    def delete_pod(self, app, namespace, pod_name):
        if pod_name == "bad":
            raise PodNotFoundError("pod bad 不存在或不屬於此應用，拒绝刪除")
        if pod_name == "boom":
            raise AppOpsError("kubectl 結束碼 1：fake failure")
        return {"deleted": pod_name, "namespace": namespace, "mock": False}


@pytest.fixture
def fake_real_ops(monkeypatch):
    monkeypatch.setattr(k8s_app_ops, "get_app_ops", lambda: _FakeOps())
    monkeypatch.setattr("app.services.k8s_exec_real.resolve_namespace", lambda app: "t-db1")


def test_router_real_ops_list_and_delete(client, fake_real_ops, tenant):
    app_id = _create_app(client)
    r = client.get(f"/v1/apps/{app_id}/pods", headers=HDRS)
    assert r.status_code == 200
    assert r.json()[0]["name"] == "p1"
    r = client.delete(f"/v1/apps/{app_id}/pods/good-pod", headers=HDRS)
    assert r.status_code == 200
    assert r.json() == {"app_id": app_id, "pod": "good-pod", "namespace": "t-db1", "deleted": True, "mock": False}


def test_router_real_ops_404_and_502_mapping(client, fake_real_ops, tenant):
    app_id = _create_app(client)
    r = client.delete(f"/v1/apps/{app_id}/pods/bad", headers=HDRS)
    assert r.status_code == 404
    r = client.delete(f"/v1/apps/{app_id}/pods/boom", headers=HDRS)
    assert r.status_code == 502
