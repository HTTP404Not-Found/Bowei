"""欠費停機執行鉤子（任務 1.46）：縮 0 副本＋撤除路由，可注入、可 mock。

補上 STATUS 記載的「實際停機（縮 0、撤路由）未接集群」缺口：
提供 ``SuspensionExecutor``，把狀態機的 ``on_suspend`` / ``on_resume``
轉成具體的集群操作——

- 停機：該租戶namespace下所有 Deployment 縮到 0 副本（快照原副本數），
  並撤除 subdomain 路由（HTTPRoute delete）。
- 恢復：從快照把副本數還原、重建路由。

叢集操作以 ``ClusterClient`` Protocol 表達（真實實作用 kubectl/API，
此處附 ``MockClusterClient`` 記錄呼叫供測試），不依賴 kubernetes 套件、
不連真實集群。呼叫端（portal backend suspension.py 或 cron）注入：

    worker.on_scale_down(tenant, executor.make_suspend_hook(tenant))

也可用 ``attach_suspension(worker, client)`` 一次掛好所有已註冊租戶。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Protocol

from .worker import BillingWorker


class ClusterClient(Protocol):
    """集群操作介面（真实實作走 k8s API／kubectl；此處只有 mock）。"""

    def scale_deployment(self, namespace: str, deployment: str, replicas: int) -> None:
        """設定 Deployment 副本數。"""

    def get_replicas(self, namespace: str, deployment: str) -> int:
        """讀取目前副本數（停機前快照用）。"""

    def list_deployments(self, namespace: str) -> list[str]:
        """列出 namespace 内所有 Deployment 名。"""

    def delete_route(self, namespace: str, hostname: str) -> None:
        """撤除 subdomain 路由（HTTPRoute／Traefik ingress）。"""

    def create_route(self, namespace: str, hostname: str) -> None:
        """重建 subdomain 路由（恢復用）。"""


@dataclass
class MockClusterClient:
    """mock 集群：記錄所有呼叫，副本數可由 ``replicas`` 預注入。"""

    replicas: dict[tuple[str, str], int] = field(default_factory=dict)
    deployments: dict[str, list[str]] = field(default_factory=dict)
    routes: set[tuple[str, str]] = field(default_factory=set)
    calls: list[tuple] = field(default_factory=list)

    def scale_deployment(self, namespace: str, deployment: str, replicas: int) -> None:
        self.calls.append(("scale", namespace, deployment, replicas))
        self.replicas[(namespace, deployment)] = replicas

    def get_replicas(self, namespace: str, deployment: str) -> int:
        return self.replicas.get((namespace, deployment), 0)

    def list_deployments(self, namespace: str) -> list[str]:
        return list(self.deployments.get(namespace, []))

    def delete_route(self, namespace: str, hostname: str) -> None:
        self.calls.append(("delete_route", namespace, hostname))
        self.routes.discard((namespace, hostname))

    def create_route(self, namespace: str, hostname: str) -> None:
        self.calls.append(("create_route", namespace, hostname))
        self.routes.add((namespace, hostname))


@dataclass
class SuspensionExecutor:
    """停機／恢復執行器。快照存記憶體；正式部署可換 DB 後端，介面不變。"""

    client: ClusterClient
    # 停機前快照：{namespace: {deployment: replicas}}
    snapshots: dict[str, dict[str, int]] = field(default_factory=dict)
    # 路由快照：{namespace: [hostname, ...]}
    route_snapshots: dict[str, list[str]] = field(default_factory=dict)
    suspended: set[str] = field(default_factory=set)  # 已停機 namespace

    def suspend(self, namespace: str) -> None:
        """缩 0 所有 Deployment＋撤除路由（先快照）。冪等：已停機不重做。"""
        if namespace in self.suspended:
            return
        snap: dict[str, int] = {}
        for dep in self.client.list_deployments(namespace):
            snap[dep] = self.client.get_replicas(namespace, dep)
            self.client.scale_deployment(namespace, dep, 0)
        self.snapshots[namespace] = snap
        # 撤路由：以快照集合为准（呼叫端可先 register_routes 註冊）
        self.route_snapshots.setdefault(namespace, [])
        for host in self.route_snapshots[namespace]:
            self.client.delete_route(namespace, host)
        self.suspended.add(namespace)

    def resume(self, namespace: str) -> None:
        """從快照還原副本數與路由。未停機過则不做事。"""
        if namespace not in self.suspended:
            return
        snap = self.snapshots.get(namespace, {})
        for dep, replicas in snap.items():
            self.client.scale_deployment(namespace, dep, replicas)
        for host in self.route_snapshots.get(namespace, []):
            self.client.create_route(namespace, host)
        self.suspended.discard(namespace)

    def register_routes(self, namespace: str, hostnames: list[str]) -> None:
        """註冊租戶的 subdomain 路由（停機時撤、恢復時建）。"""
        self.route_snapshots.setdefault(namespace, [])
        for h in hostnames:
            if h not in self.route_snapshots[namespace]:
                self.route_snapshots[namespace].append(h)

    def make_suspend_hook(self, namespace: str) -> Callable[[], None]:
        """产生状态机 on_suspend 用的 hook。"""
        return lambda: self.suspend(namespace)

    def make_resume_hook(self, namespace: str) -> Callable[[], None]:
        """产生状态机 on_resume 用的 hook。"""
        return lambda: self.resume(namespace)


def attach_suspension(worker: BillingWorker, executor: SuspensionExecutor) -> None:
    """把停機／恢復鉤子挂到 worker 所有已註冊租戶。

    - on_scale_down hooks：停機時執行 suspend。
    - 状态机 on_resume：改接 resume hook（原本 worker._resume 是 no-op，
      這裡以包一層方式補上恢复动作，不改既有 worker.py）。
    """
    for tenant, tb in worker.tenants.items():
        worker.on_scale_down(tenant, executor.make_suspend_hook(tb.namespace))
        machine = worker.machines[tenant]
        existing_resume = machine.on_resume
        ns = tb.namespace

        def _resume(ns=ns, existing=existing_resume) -> None:
            executor.resume(ns)
            if existing:
                existing()

        machine.on_resume = _resume
