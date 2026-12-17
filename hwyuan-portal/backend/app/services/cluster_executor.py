"""Cluster-side executor（工作包 MF；task 1.54 DoD「立即執行」）。

背景（docs/WORKPKG-JM.md 未解決 #1、#3）：``POST /v1/admin/rebalance`` 的
``execute`` 原本只寫 audit_logs＋發布 SSE 事件，**不實際搬移 Pod**；
``:cordon``／``:drain`` 也只改 portal DB 狀態。本模組補上叢集層executor：

- ``KubectlClusterExecutor``：以 ``kubectl cordon``／``uncordon``／``drain``
  子程序對真集群操作（runner 可注入，預設 subprocess；不寫入任何
  kubeconfig／憑据，認證由 kubectl 環境 KUBECONFIG／IRSA 提供）。
- ``RecordingClusterExecutor``：确定性的 mock（記錄呼叫、不动集群），
  測試與本地 demo 預設使用。
- ``select_hot_nodes()``／``execute_rebalance()``：rebalance 選點與執行
  邏輯——利用率（CPU／記憶體取较大者）達門檻的工作節點，先 cordon
  （禁止新排程）再 drain（驅逐既有 Pod，由排程器重排到其他節點），
  同步更新 portal ``nodes`` 狀態並回傳搬移結果。

Factory ``get_cluster_executor()``：環境變數 ``PORTAL_CLUSTER_BACKEND``
＝``kubectl`` 時回傳真集群 executor，否則（預設）回傳 Recording mock，
router 協定不變（沿用 ``k8s_exec.get_log_streamer()`` 的模式）。
"""
from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass, field
from typing import Protocol

from app.models import Node

# ---------------------------------------------------------------------------
# 常數與例外
# ---------------------------------------------------------------------------

#: threshold_percent 未設定時 execute 使用的預設利用率門檻（%）。
DEFAULT_THRESHOLD_PERCENT = 80

#: ``kubectl drain`` 等待 Pod 驅逐完成的上限（秒）。
DRAIN_TIMEOUT_S = 120

#: 子程序預設逾時（秒）。
COMMAND_TIMEOUT_S = 150


class ClusterCommandError(RuntimeError):
    """kubectl 指令非零結束或不存在。"""


# ---------------------------------------------------------------------------
# Executor 介面與實作
# ---------------------------------------------------------------------------


class ClusterExecutor(Protocol):
    """叢集層節點操作介面（以 node **name** 為識別）。"""

    def cordon(self, node_name: str) -> None: ...

    def uncordon(self, node_name: str) -> None: ...

    def drain(self, node_name: str) -> None: ...

    def nodes(self) -> str:
        """唯讀：``kubectl get nodes`` 原文輸出（驗證／同步用）。"""
        ...


def _subprocess_runner(argv: list[str], timeout_s: int = COMMAND_TIMEOUT_S) -> str:
    """預設執行器：subprocess.run（argv list，不经 shell）。"""
    try:
        proc = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
    except FileNotFoundError as exc:
        raise ClusterCommandError(f"kubectl 不存在：{exc}") from exc
    except subprocess.TimeoutExpired as exc:
        raise ClusterCommandError(f"kubectl 逾時（{timeout_s}s）：{' '.join(argv)}") from exc
    if proc.returncode != 0:
        raise ClusterCommandError(
            f"kubectl 結束碼 {proc.returncode}：{(proc.stderr or '').strip()[:500]}"
        )
    return proc.stdout or ""


class KubectlClusterExecutor:
    """经 kubectl 子程序對真集群 cordon／uncordon／drain（工作包 MF）。

    - 指令組裝見 ``build_*`` 函式（可單獨測試、逐字斷言）。
    - ``runner(argv) -> str`` 可注入；測試用 fake runner，不打真集群。
    - drain 採 ``--ignore-daemonsets --delete-emptydir-data``：DaemonSet
      不驅逐、emptyDir 內容可丟（租戶 pod 不該依赖），與 lab 叢集
      （RKE2＋descheduler 1.51）的既有慣例一致。
    """

    def __init__(
        self,
        runner=None,
        kubectl_bin: str = "kubectl",
        drain_timeout_s: int = DRAIN_TIMEOUT_S,
    ) -> None:
        self._runner = runner or _subprocess_runner
        self._kubectl_bin = kubectl_bin
        self._drain_timeout_s = drain_timeout_s

    def cordon(self, node_name: str) -> None:
        self._runner(build_cordon_command(node_name, self._kubectl_bin))

    def uncordon(self, node_name: str) -> None:
        self._runner(build_uncordon_command(node_name, self._kubectl_bin))

    def drain(self, node_name: str, pod_selector: str | None = None) -> None:
        self._runner(
            build_drain_command(
                node_name, self._kubectl_bin, self._drain_timeout_s, pod_selector
            ),
            timeout_s=self._drain_timeout_s + 30,
        )

    def nodes(self) -> str:
        return self._runner(build_nodes_command(self._kubectl_bin))


def build_cordon_command(node_name: str, kubectl_bin: str = "kubectl") -> list[str]:
    return [kubectl_bin, "cordon", node_name]


def build_uncordon_command(node_name: str, kubectl_bin: str = "kubectl") -> list[str]:
    return [kubectl_bin, "uncordon", node_name]


def build_drain_command(
    node_name: str,
    kubectl_bin: str = "kubectl",
    timeout_s: int = DRAIN_TIMEOUT_S,
    pod_selector: str | None = None,
) -> list[str]:
    cmd = [
        kubectl_bin,
        "drain",
        node_name,
        "--ignore-daemonsets",
        "--delete-emptydir-data",
        f"--timeout={timeout_s}s",
    ]
    if pod_selector:
        # 只驅逐符合 selector 的 Pod（共享集群上的安全演練用；
        # 完整 drain 不傳此參數）。
        cmd.extend(["--pod-selector", pod_selector])
    return cmd


def build_nodes_command(kubectl_bin: str = "kubectl") -> list[str]:
    return [kubectl_bin, "get", "nodes", "-o", "wide"]


class RecordingClusterExecutor:
    """確定性 mock：記錄所有呼叫（``calls`` list），不动集群。

    ``fail_on`` 指定要抛 ``ClusterCommandError`` 的 ``(method, node)``，
    供測試 502 路徑。
    """

    def __init__(self, fail_on: set[tuple[str, str]] | None = None) -> None:
        self.calls: list[tuple[str, str]] = []
        self._fail_on = fail_on or set()

    def _record(self, method: str, node_name: str) -> None:
        if (method, node_name) in self._fail_on:
            raise ClusterCommandError(f"mock 失敗：{method} {node_name}")
        self.calls.append((method, node_name))

    def cordon(self, node_name: str) -> None:
        self._record("cordon", node_name)

    def uncordon(self, node_name: str) -> None:
        self._record("uncordon", node_name)

    def drain(self, node_name: str, pod_selector: str | None = None) -> None:
        self._record("drain", node_name)

    def nodes(self) -> str:
        self._record("nodes", "")
        return "NAME  STATUS   ROLES  AGE\nnode-1  Ready    worker 1d"


def get_cluster_executor() -> ClusterExecutor:
    """Factory：``PORTAL_CLUSTER_BACKEND=kubectl`` 時回傳
    KubectlClusterExecutor，否則（預設）回傳 RecordingClusterExecutor。
    """
    backend = os.environ.get("PORTAL_CLUSTER_BACKEND", "mock").lower()
    if backend == "kubectl":
        return KubectlClusterExecutor()
    return RecordingClusterExecutor()


# ---------------------------------------------------------------------------
# Rebalance 選點與執行（execute 的叢集層本體）
# ---------------------------------------------------------------------------


def node_utilization_percent(node: Node) -> int:
    """節點利用率（%）：CPU 與記憶體用量佔容量比例取较大者。

    容量为 0 時視為 0（不猜）；四捨五入至整數百分比。
    """
    cpu_pct = (
        round(node.cpu_used_millicores / node.cpu_capacity_millicores * 100)
        if node.cpu_capacity_millicores
        else 0
    )
    mem_pct = (
        round(node.memory_used_mb / node.memory_capacity_mb * 100)
        if node.memory_capacity_mb
        else 0
    )
    return max(cpu_pct, mem_pct)


def select_hot_nodes(nodes: list[Node], threshold_percent: int) -> list[Node]:
    """選出利用率 >= threshold_percent 的節點，依利用率降序（最熱優先）。"""
    hot = [n for n in nodes if node_utilization_percent(n) >= threshold_percent]
    hot.sort(key=node_utilization_percent, reverse=True)
    return hot


@dataclass
class NodeMove:
    """單一節點的搬移結果（寫入 audit detail 與 API 回應）。"""

    node_name: str
    utilization_percent: int
    cordoned: bool = False
    drained: bool = False
    status: str = "pending"  # pending | cordoned | draining | failed
    error: str | None = None

    def to_dict(self) -> dict:
        return {
            "node_name": self.node_name,
            "utilization_percent": self.utilization_percent,
            "cordoned": self.cordoned,
            "drained": self.drained,
            "status": self.status,
            "error": self.error,
        }


@dataclass
class RebalanceExecution:
    """一次 execute 的完整結果。"""

    threshold_percent: int
    moves: list[NodeMove] = field(default_factory=list)

    @property
    def moved_nodes(self) -> list[str]:
        return [m.node_name for m in self.moves if m.drained]

    def to_dict(self) -> dict:
        return {
            "threshold_percent": self.threshold_percent,
            "moved_nodes": self.moved_nodes,
            "moves": [m.to_dict() for m in self.moves],
        }


def execute_rebalance(
    nodes: list[Node],
    *,
    threshold_percent: int | None,
    executor: ClusterExecutor,
) -> RebalanceExecution:
    """对候選節點執行真正的 rebalance：cordon → drain → 更新 DB 狀態。

    - ``nodes``：呼叫端已依 scope／status 篩選過的工作節點（active）。
    - 門檻：``threshold_percent`` 为 None 时用 ``DEFAULT_THRESHOLD_PERCENT``。
    - 每个 hot 節點：``executor.cordon`` → ``executor.drain``，成功後
      portal ``nodes.status`` 依序標為 ``cordoned``→``draining``。
    - 單一節點失敗不中斷其餘節點（best-effort），失敗記在
      ``NodeMove.error``，狀態保持原值（呼叫端负责落盘）。
    """
    threshold = threshold_percent if threshold_percent is not None else DEFAULT_THRESHOLD_PERCENT
    execution = RebalanceExecution(threshold_percent=threshold)

    for node in select_hot_nodes(nodes, threshold):
        move = NodeMove(
            node_name=node.name,
            utilization_percent=node_utilization_percent(node),
        )
        try:
            executor.cordon(node.name)
            move.cordoned = True
            node.status = "cordoned"
            executor.drain(node.name)
            move.drained = True
            node.status = "draining"
            move.status = "draining"
        except ClusterCommandError as exc:
            move.status = "failed"
            move.error = str(exc)
        execution.moves.append(move)

    return execution