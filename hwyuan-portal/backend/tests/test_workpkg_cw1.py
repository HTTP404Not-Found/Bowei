"""WORKPKG-CW1 測試：ubuntu app Degraded 根因修正＋4 項平台修正。

根因（集群實測）：Pod 為 Pending／FailedScheduling（非 CrashLoopBackOff）；
Degraded 時序由 progressDeadlineSeconds=600 解釋。本檔覆蓋：

1. ``argocd_kubectl._helm_parameters``：command／args／env 傳遞、
   keep terminal（stdin＋tty）映射、副本固定 1、不補 80 埠、不送 autoscaling。
2. ``k8s_app_ops.pod_diagnostics``／``app_pod_diagnostics``：deploy_stalled
   audit 帶 pod 實際狀態（FailedScheduling 訊息、CrashLoopBackOff、exit 0）。
3. ``k8s_exec_real``：pod 存在但非 Running → ``PodNotReadyError``（非
   ``PodNotFoundError``）；無 pod 仍為 ``PodNotFoundError``。

全部離線（FakeRunner／SimpleNamespace／注入 seam），零集群呼叫。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.services.argocd_kubectl import KubectlArgoCDClient, _helm_parameters
from app.services.app_reconciler import AppSpec
from app.services.k8s_app_ops import (
    KubectlAppOps,
    MockAppOps,
    filter_app_pods,
    parse_pods,
    pod_diagnostics,
)
from app.services.k8s_exec_real import (
    KubernetesExecClient,
    PodInfo,
    PodNotReadyError,
    PodNotFoundError,
    match_app_pods,
    select_pod,
)

ECR = "175827184138.dkr.ecr.us-west-2.amazonaws.com"
ECR_REF = f"{ECR}/docker-hub/library-ubuntu@sha256:{'a' * 64}"


class FakeRunner:
    """依序回傳预设 (rc, stdout, stderr)；記錄所有呼叫（BO1 同款）。"""

    def __init__(self, responses=None):
        self.responses = list(responses or [])
        self.calls: list[list[str]] = []

    def __call__(self, argv, stdin=None, **kwargs):
        self.calls.append(list(argv))
        if self.responses:
            return self.responses.pop(0)
        return 0, "", ""


def _spec(values: dict, image: str = "ubuntu:22.04", replicas: int = 1) -> AppSpec:
    return AppSpec(
        name="alice--ubuntu",
        image=image,
        replicas=replicas,
        values={
            "os": "linux",
            "mode": "service",
            "run_options": {},
            "cpu_millicores": 500,
            "memory_mb": 1024,
            "namespace": "t-alice",
            "app_id": "abc123",
            "subdomain": "ubuntu-alice.apps.hwyuan.uk",
            **values,
        },
    )


def _params(spec: AppSpec) -> dict[str, str]:
    return {p["name"]: p["value"] for p in _helm_parameters(spec)}


# ---------------------------------------------------------------------------
# 1) helm parameters：command／args／env 傳遞（推斷 4 修正）
# ---------------------------------------------------------------------------


def test_helm_parameters_command_args_env_passthrough():
    """使用者自訂 command／args／env 必須進 helm parameters——舊實作只傳
    ports／resources／autoscaling，run_options.command 與 env 被靜默丟棄
    （ubuntu app 實測：Deployment 無 command/env）。"""
    spec = _spec(
        {
            "run_options": {
                "command": ["sleep", "infinity"],
                "args": ["3600"],
                "env": {"GREETING": "hello world", "RETRIES": "3"},
            }
        }
    )
    params = _params(spec)
    assert params["command[0]"] == "sleep"
    assert params["command[1]"] == "infinity"
    assert params["args[0]"] == "3600"
    assert params["env[0].name"] == "GREETING"
    assert params["env[0].value"] == "hello world"
    assert params["env[1].name"] == "RETRIES"
    assert params["env[1].value"] == "3"


def test_helm_parameters_no_command_env_when_absent():
    """未填 command／args／env 時不送對應參數（chart 預設空陣列＝沿用映像）。"""
    params = _params(_spec({"run_options": {"ports": [80]}}))
    assert not any(name.startswith("command[") for name in params)
    assert not any(name.startswith("args[") for name in params)
    assert not any(name.startswith("env[") for name in params)


# ---------------------------------------------------------------------------
# 2) keep terminal（stdin＋tty）：模式合併（使用者採納設計）
# ---------------------------------------------------------------------------


def test_keep_terminal_maps_stdin_tty_and_pins_replicas():
    """run_options.stdin／tty（前端「保持終端」開關，等同 docker run -it）→
    chart stdin＋tty 兩值；副本固定 1（覆蓋 spec.replicas）。"""
    spec = _spec(
        {"run_options": {"stdin": True, "tty": True}},
        replicas=3,
    )
    params = _params(spec)
    assert params["stdin"] == "True" or params["stdin"] == "true"
    assert params["tty"] == "True" or params["tty"] == "true"
    assert params["replicas"] == "1"


def test_mode_interactive_maps_stdin_tty():
    """chart 的 ``mode: interactive`` 對應成 stdin＋tty 兩值（向後相容）。"""
    spec = _spec({"mode": "interactive"})
    params = _params(spec)
    assert params["mode"] == "interactive"
    assert params["stdin"] in ("True", "true")
    assert params["tty"] in ("True", "true")
    assert params["replicas"] == "1"


def test_keep_terminal_no_autoscaling_no_port80():
    """keep terminal 開啟時：不送 autoscaling（HPA minReplicas 會蓋掉固定 1
    副本）、無 ports 也不自動補 80（沒有服務在聽）。"""
    spec = _spec(
        {
            "run_options": {
                "tty": True,
                "autoscaling": {"enabled": True, "min": 2, "max": 6},
            }
        },
        replicas=1,
    )
    params = _params(spec)
    assert "autoscaling.enabled" not in params
    assert not any(name.startswith("ports[") for name in params)


def test_service_mode_default_port80_regression():
    """回歸：一般 service 模式無 ports 仍自動補 80（BO1 根因修正保留）。"""
    params = _params(_spec({"run_options": {}}))
    assert params["ports[0].containerPort"] == "80"
    assert params["ports[0].expose"] == "http"


# ---------------------------------------------------------------------------
# 3) pod_diagnostics：deploy_stalled audit 帶 pod 實際狀態（修正 3）
# ---------------------------------------------------------------------------


def _app_stub(app_id="app-1", name="ubuntu"):
    return SimpleNamespace(
        id=app_id,
        name=name,
        tenant=SimpleNamespace(username="alice", namespace="t-x"),
    )


INSTANCE = "app.kubernetes.io/instance"  # ArgoCD／Helm release label（BR1 fallback）


def _raw_pod(name, phase, *, labels=None, node=None, conditions=None,
             container_statuses=None):
    return {
        "metadata": {"name": name, "labels": dict(labels or {})},
        "spec": {"nodeName": node} if node else {},
        "status": {
            "phase": phase,
            **({"conditions": conditions} if conditions else {}),
            **({"containerStatuses": container_statuses} if container_statuses else {}),
        },
    }


def test_pod_diagnostics_failed_scheduling():
    """ubuntu app 實測案例：Pending＋PodScheduled=False＋FailedScheduling
    訊息要完整帶進 audit（讓管理員看出卡在哪一層）。"""
    pods = parse_pods(
        {
            "items": [
                _raw_pod(
                    "t-x--ubuntu-5f5f86f8f6-6mw8g",
                    "Pending",
                    labels={INSTANCE: "alice--ubuntu"},
                    node=None,
                    conditions=[
                        {
                            "type": "PodScheduled",
                            "status": "False",
                            "reason": "Unschedulable",
                            "message": (
                                "0/6 nodes are available: 1 node(s) had untolerated "
                                "taint(s), 2 Insufficient cpu, 3 node(s) didn't match "
                                "Pod's node affinity/selector."
                            ),
                        }
                    ],
                ),
                _raw_pod("other-pod", "Running"),
            ]
        }
    )
    diags = pod_diagnostics(pods, _app_stub(name="ubuntu"))
    assert len(diags) == 1  # other-pod 被 filter_app_pods 滤掉
    d = diags[0]
    assert d["phase"] == "Pending"
    assert d["schedulable"] is False
    assert "Insufficient cpu" in d["schedule_message"]
    assert d["node"] is None


def test_pod_diagnostics_crashloop_exit0():
    """ CrashLoopBackOff＋restarts＋最近 terminated exit 0（常駐映像無 TTY
    立刻結束的典型訊號）都要出現。"""
    pods = parse_pods(
        {
            "items": [
                _raw_pod(
                    "t-x--web-abc123",
                    "Running",
                    labels={INSTANCE: "alice--web"},
                    node="ip-172-31-10-44",
                    container_statuses=[
                        {
                            "name": "app",
                            "restartCount": 7,
                            "state": {
                                "waiting": {
                                    "reason": "CrashLoopBackOff",
                                    "message": "back-off 5m0s restarting failed container",
                                }
                            },
                            "lastState": {
                                "terminated": {"exitCode": 0, "reason": "Completed"}
                            },
                        }
                    ],
                )
            ]
        }
    )
    diags = pod_diagnostics(pods, _app_stub(name="web"))
    assert len(diags) == 1
    d = diags[0]
    assert d["waiting_reason"] == "CrashLoopBackOff"
    assert d["restarts"] == 7
    assert d["last_exit_code"] == 0
    assert d["last_exit_reason"] == "Completed"


def test_pod_diagnostics_best_effort_missing_fields():
    """欄位缺失不擲例外（audit 增強不能中斷狀態回寫）。"""
    diags = pod_diagnostics([{"metadata": {}}, {"metadata": {"name": "p"}}], _app_stub())
    assert all(isinstance(d, dict) for d in diags)


def test_kubectl_app_ops_diagnostics_and_mock():
    """KubectlAppOps.app_pod_diagnostics 走 runner（離線 fake，回 dict）；mock 回空。"""

    def runner_ok(argv, timeout_s=150, input_text=None):
        return {
            "rc": 0,
            "stdout": (
                '{"items":[{"metadata":{"name":"t-x--ubuntu-1",'
                '"labels":{"app.kubernetes.io/instance":"alice--ubuntu"}},'
                '"status":{"phase":"Pending"}}]}'
            ),
            "stderr": "",
        }

    def runner_fail(argv, timeout_s=150, input_text=None):
        return {"rc": 1, "stdout": "", "stderr": "connection refused"}

    ops = KubectlAppOps(runner=runner_ok)
    diags = ops.app_pod_diagnostics(_app_stub(name="ubuntu"), "t-x")
    assert diags and diags[0]["phase"] == "Pending"

    # kubectl 失敗 → best-effort 空列表
    failing = KubectlAppOps(runner=runner_fail)
    assert failing.app_pod_diagnostics(_app_stub(name="ubuntu"), "t-x") == []

    mock = MockAppOps()
    assert mock.app_pod_diagnostics(_app_stub(), "t-x") == []
    assert mock.implements_real_ops is False


# ---------------------------------------------------------------------------
# 4) terminal 錯誤訊息：pod 存在但非 Running ≠ PodNotFound（修正 4）
# ---------------------------------------------------------------------------


def _exec_app(name="ubuntu", app_id="app-1", tenant_ns="t-x"):
    return SimpleNamespace(
        id=app_id,
        name=name,
        tenant=SimpleNamespace(username="alice", namespace=tenant_ns),
    )


def test_match_app_pods_includes_non_running():
    pods = [
        PodInfo(name="t-x--ubuntu-1", phase="Pending", labels={INSTANCE: "alice--ubuntu"}),
        PodInfo(
            name="t-x--ubuntu-2",
            phase="Failed",
            labels={INSTANCE: "alice--ubuntu"},
            waiting_reason="CrashLoopBackOff",
        ),
        PodInfo(name="other", phase="Running"),
    ]
    matched = match_app_pods(pods, _exec_app())
    assert [p.name for p in matched] == ["t-x--ubuntu-1", "t-x--ubuntu-2"]
    # select_pod 仍只取 Running（attach 目標语义不变）
    assert select_pod(pods, _exec_app()) is None


def test_open_session_pod_not_ready_message():
    """pod 存在但全部非 Running → PodNotReadyError（帶 phase／waiting reason），
    不再是誤導的 PodNotFoundError。"""

    async def pod_lister(namespace):
        return [
            PodInfo(
                name="t-x--ubuntu-5f5f86f8f6",
                phase="Pending",
                labels={INSTANCE: "alice--ubuntu"},
                waiting_reason="ContainerCreating",
            )
        ]

    async def ws_opener(pod_name, namespace, *, command, container, tty, mode):
        raise AssertionError("不應該開啟 session")

    client = KubernetesExecClient(pod_lister=pod_lister, ws_opener=ws_opener)
    with pytest.raises(PodNotReadyError) as excinfo:
        import asyncio

        asyncio.run(client.open_session(_exec_app(), command=["sh"]))
    msg = str(excinfo.value)
    assert "ContainerCreating" in msg
    assert "Pending" in msg
    assert "無法開啟終端機" in msg


def test_open_session_no_pod_still_not_found():
    """真正沒有 pod（其他应用的 pod 存在）→ 仍為 PodNotFoundError。"""

    async def pod_lister(namespace):
        return [PodInfo(name="gitea-0", phase="Running")]

    async def ws_opener(pod_name, namespace, *, command, container, tty, mode):
        raise AssertionError("不應該開啟 session")

    client = KubernetesExecClient(pod_lister=pod_lister, ws_opener=ws_opener)
    with pytest.raises(PodNotFoundError):
        import asyncio

        asyncio.run(client.open_session(_exec_app(name="ubuntu"), command=["sh"]))

def test_env_numeric_values_are_forced_to_string():
    """純數字 env（如 MYSQL_ROOT_PASSWORD=123456）要加 forceString，否則 helm 解析成數字、StatefulSet 驗證失敗。"""
    from app.services.app_reconciler import AppSpec
    from app.services.argocd_kubectl import _helm_parameters

    spec = AppSpec(
        name="u--db",
        image="mariadb:11",
        replicas=1,
        values={"namespace": "t-u", "run_options": {"env": {"PW": "123456", "NAME": "x"}}},
    )
    by_name = {p["name"]: p for p in _helm_parameters(spec)}
    assert by_name["env[0].value"]["value"] == "123456"
    assert by_name["env[0].value"].get("forceString") is True
    assert by_name["env[1].value"].get("forceString") is True
