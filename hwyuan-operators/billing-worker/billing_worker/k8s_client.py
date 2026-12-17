"""1.46 真实 k8s 介面骨架：以 kubectl 子程序实作 ``ClusterClient`` 协议。

``suspension.ClusterClient`` 是 Protocol；本模块提供其真实实作骨架——
所有集群操作经 ``kubectl`` 子程序下达，``runner`` 可注入
（预设为 ``subprocess.run``），测试用 FakeRunner，不碰真实集群。

操作对应：
- ``scale_deployment``  → ``kubectl scale deployment/<name> -n <ns> --replicas=N``
- ``get_replicas``      → ``kubectl get deployment/<name> -o jsonpath={.spec.replicas}``
- ``list_deployments``  → ``kubectl get deployments -o jsonpath={.items[*].metadata.name}``
- ``delete_route``      → ``kubectl delete httproute/<hostname> -n <ns> --ignore-not-found``
- ``create_route``      → ``kubectl apply -f -``（套用预注册 manifest）

设计边界：
- 路由操作假设 HTTPRoute 资源名＝subdomain hostname。【不確定】实际部署的
  route 命名惯例应以 portal／gateway 实作为准；不符时此处需调整。
- ``create_route`` 需要预先注册的 manifest（``register_route_manifest``）；
  未注册时抛 ``KubectlError``（fail-loud，恢复流程不静默跳过）。
- 不写任何 kubeconfig／凭据；认证由kubectl 环境（KUBECONFIG／IRSA 等）提供。
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from typing import Callable

Runner = Callable[[list[str], "str | None"], "tuple[int, str, str]"]
"""``(argv, stdin) -> (returncode, stdout, stderr)``。"""


class KubectlError(RuntimeError):
    """kubectl 呼叫失败（非零结束码、输出解析失败或 manifest 缺失）。"""


def default_runner(argv: list[str], stdin: str | None = None) -> tuple[int, str, str]:
    """预设 runner：subprocess.run（60 秒超时）。"""
    proc = subprocess.run(  # nosec - argv 为列表，不经 shell
        argv,
        input=stdin,
        capture_output=True,
        text=True,
        timeout=60,
    )
    return proc.returncode, proc.stdout, proc.stderr


@dataclass
class KubectlClusterClient:
    """以 kubectl 子程序实作 ``suspension.ClusterClient`` 协议。"""

    runner: Runner = field(default_factory=lambda: default_runner)
    context: str | None = None  # 指定 kubeconfig context（可选）
    route_manifests: dict[tuple[str, str], str] = field(default_factory=dict)
    calls: list[tuple[list[str], "str | None"]] = field(default_factory=list)

    # --- 内部 ---

    def _argv(self, *args: str) -> list[str]:
        base = ["kubectl", *args]
        if self.context:
            base += ["--context", self.context]
        return base

    def _run(self, argv: list[str], stdin: str | None = None) -> tuple[int, str, str]:
        self.calls.append((list(argv), stdin))
        return self.runner(argv, stdin)

    def _check(self, rc: int, out: str, err: str, what: str) -> str:
        if rc != 0:
            raise KubectlError(f"kubectl {what} failed (rc={rc}): {err.strip()[:200]}")
        return out

    # --- ClusterClient 协议 ---

    def register_route_manifest(self, namespace: str, hostname: str, manifest_yaml: str) -> None:
        """注册恢复时要 ``kubectl apply`` 的路由 manifest。"""
        self.route_manifests[(namespace, hostname)] = manifest_yaml

    def scale_deployment(self, namespace: str, deployment: str, replicas: int) -> None:
        argv = self._argv(
            "scale", f"deployment/{deployment}", "-n", namespace, f"--replicas={replicas}"
        )
        rc, out, err = self._run(argv)
        self._check(rc, out, err, f"scale {namespace}/{deployment}")

    def get_replicas(self, namespace: str, deployment: str) -> int:
        argv = self._argv(
            "get", f"deployment/{deployment}", "-n", namespace,
            "-o", "jsonpath={.spec.replicas}",
        )
        rc, out, err = self._run(argv)
        if rc != 0:
            if "NotFound" in err or "not found" in err:
                return 0  # deployment 不存在视为 0 副本（与 MockClusterClient 一致）
            raise KubectlError(f"kubectl get replicas failed (rc={rc}): {err.strip()[:200]}")
        text = out.strip()
        return int(text) if text else 0

    def list_deployments(self, namespace: str) -> list[str]:
        argv = self._argv(
            "get", "deployments", "-n", namespace,
            "-o", "jsonpath={.items[*].metadata.name}",
        )
        rc, out, err = self._run(argv)
        self._check(rc, out, err, f"list deployments {namespace}")
        return out.split()

    def delete_route(self, namespace: str, hostname: str) -> None:
        argv = self._argv(
            "delete", f"httproute/{hostname}", "-n", namespace, "--ignore-not-found"
        )
        rc, out, err = self._run(argv)
        self._check(rc, out, err, f"delete route {namespace}/{hostname}")

    def create_route(self, namespace: str, hostname: str) -> None:
        manifest = self.route_manifests.get((namespace, hostname))
        if manifest is None:
            raise KubectlError(
                f"no route manifest registered for ({namespace}, {hostname}); "
                "call register_route_manifest() before resume"
            )
        argv = self._argv("apply", "-f", "-", "-n", namespace)
        rc, out, err = self._run(argv, stdin=manifest)
        self._check(rc, out, err, f"create route {namespace}/{hostname}")