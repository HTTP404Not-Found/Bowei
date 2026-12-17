"""1.46 测试：KubectlClusterClient（kubectl 子程序骨架）＋ SuspensionExecutor 整合。

全部注入 FakeRunner，不碰真实集群、不执行 kubectl。
"""

from __future__ import annotations

import pytest

from billing_worker.k8s_client import KubectlClusterClient, KubectlError
from billing_worker.suspension import SuspensionExecutor


class FakeRunner:
    """按 argv 子字串匹配回预设回应；记录所有 (argv, stdin) 呼叫。"""

    def __init__(self, default=(0, "", "")):
        self.calls: list[tuple[list[str], "str | None"]] = []
        self.responses: list[tuple[str, tuple[int, str, str]]] = []
        self.default = default

    def queue(self, match: str, response: tuple[int, str, str]) -> None:
        self.responses.append((match, response))

    def __call__(self, argv, stdin=None):
        self.calls.append((list(argv), stdin))
        joined = " ".join(argv)
        for match, resp in self.responses:
            if match in joined:
                return resp
        return self.default


NOT_FOUND = (1, "", 'Error from server (NotFound): deployments.apps "web" not found')


# --- 命令构造 ---


def test_scale_builds_kubectl_command():
    runner = FakeRunner()
    client = KubectlClusterClient(runner=runner)
    client.scale_deployment("tenant-alice", "web", 0)
    argv, _ = runner.calls[0]
    assert argv == ["kubectl", "scale", "deployment/web", "-n", "tenant-alice", "--replicas=0"]


def test_scale_failure_raises_kubectl_error():
    runner = FakeRunner()
    runner.queue("scale", (1, "", "Error from server: forbidden"))
    client = KubectlClusterClient(runner=runner)
    with pytest.raises(KubectlError):
        client.scale_deployment("ns", "web", 0)


def test_context_flag_added_when_set():
    runner = FakeRunner()
    client = KubectlClusterClient(runner=runner, context="lab")
    client.list_deployments("ns")
    argv, _ = runner.calls[0]
    assert "--context" in argv and "lab" in argv


def test_get_replicas_parses_jsonpath_int():
    runner = FakeRunner()
    runner.queue("deployment/web", (0, "3\n", ""))
    client = KubectlClusterClient(runner=runner)
    assert client.get_replicas("ns", "web") == 3


def test_get_replicas_not_found_returns_zero():
    runner = FakeRunner()
    runner.queue("deployment/ghost", NOT_FOUND)
    client = KubectlClusterClient(runner=runner)
    assert client.get_replicas("ns", "ghost") == 0


def test_get_replicas_other_error_raises():
    runner = FakeRunner()
    runner.queue("deployment/web", (1, "", "error: unauthorized"))
    client = KubectlClusterClient(runner=runner)
    with pytest.raises(KubectlError):
        client.get_replicas("ns", "web")


def test_list_deployments_splits_names():
    runner = FakeRunner()
    runner.queue("get deployments", (0, "web api worker\n", ""))
    client = KubectlClusterClient(runner=runner)
    assert client.list_deployments("ns") == ["web", "api", "worker"]


def test_delete_route_uses_ignore_not_found():
    runner = FakeRunner()
    client = KubectlClusterClient(runner=runner)
    client.delete_route("ns", "alice.app.hwyuan.uk")
    argv, _ = runner.calls[0]
    assert argv[:3] == ["kubectl", "delete", "httproute/alice.app.hwyuan.uk"]
    assert "--ignore-not-found" in argv


def test_create_route_without_manifest_raises():
    client = KubectlClusterClient(runner=FakeRunner())
    with pytest.raises(KubectlError, match="no route manifest"):
        client.create_route("ns", "alice.app.hwyuan.uk")


def test_create_route_applies_manifest_via_stdin():
    runner = FakeRunner()
    client = KubectlClusterClient(runner=runner)
    manifest = "apiVersion: traefik.io/v1alpha1\nkind: HTTPRoute\n"
    client.register_route_manifest("ns", "alice.app.hwyuan.uk", manifest)
    client.create_route("ns", "alice.app.hwyuan.uk")
    argv, stdin = runner.calls[0]
    assert "apply" in argv and "-" in argv
    assert stdin == manifest


# --- 与 SuspensionExecutor 整合（1.46 完整流程）---


def test_suspend_resume_full_flow_via_kubectl_client():
    runner = FakeRunner()
    runner.queue("get deployments", (0, "web api\n", ""))
    runner.queue("deployment/web", (0, "3\n", ""))
    runner.queue("deployment/api", (0, "2\n", ""))
    client = KubectlClusterClient(runner=runner)
    client.register_route_manifest(
        "tenant-alice", "alice.app.hwyuan.uk",
        "apiVersion: traefik.io/v1alpha1\nkind: HTTPRoute\n",
    )
    executor = SuspensionExecutor(client)
    executor.register_routes("tenant-alice", ["alice.app.hwyuan.uk"])

    executor.suspend("tenant-alice")
    scale_cmds = [a for a, _ in runner.calls if "scale" in a]
    assert ["kubectl", "scale", "deployment/web", "-n", "tenant-alice", "--replicas=0"] in scale_cmds
    assert ["kubectl", "scale", "deployment/api", "-n", "tenant-alice", "--replicas=0"] in scale_cmds
    delete_cmds = [a for a, _ in runner.calls if "delete" in a]
    assert any("httproute/alice.app.hwyuan.uk" in a for a in delete_cmds)
    assert executor.suspended == {"tenant-alice"}

    executor.resume("tenant-alice")
    scale_cmds = [a for a, _ in runner.calls if "scale" in a]
    assert ["kubectl", "scale", "deployment/web", "-n", "tenant-alice", "--replicas=3"] in scale_cmds
    assert ["kubectl", "scale", "deployment/api", "-n", "tenant-alice", "--replicas=2"] in scale_cmds
    apply_calls = [(a, s) for a, s in runner.calls if "apply" in a]
    assert apply_calls and apply_calls[0][1].startswith("apiVersion")
    assert executor.suspended == set()