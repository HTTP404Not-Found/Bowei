"""tcp-gateway 主邏輯：埠分配 → listener/target group → 節點同步。

流程（DoD 1.30）：
1. 分配連接埠（NodePort 範圍）
2. 建同號 NLB listener 與 target group
3. 直接註冊所有工作節點實例（專屬方案則只註冊該租戶的專屬節點）
4. 工作節點隨 CA 增減時自動同步
5. 容量檢查：listener 數不得超過 min(50, floor(500 / 工作節點數))；池滿提示改用專屬方案
"""

from __future__ import annotations

from dataclasses import dataclass

from .capacity import available_listeners
from .nlb import MockNLBClient, plan_sync
from .ports import PortRegistry


class PoolFullError(RuntimeError):
    """埠池已滿或容量不足；提示改用專屬方案。"""


class PortConflictError(RuntimeError):
    """請求的埠已被其他租戶占用。"""


@dataclass
class TenantRouting:
    """一個租戶應用的路由狀態。"""

    tenant: str
    app: str
    port: int
    dedicated: bool = False
    dedicated_nodes: tuple[str, ...] = ()


class TcpGateway:
    """tcp-gateway 核心：管理埠分配、NLB listener/target group 與節點同步。"""

    def __init__(self, nlb: MockNLBClient | None = None, registry: PortRegistry | None = None) -> None:
        self.nlb = nlb or MockNLBClient()
        self.registry = registry or PortRegistry()
        self._routes: dict[tuple[str, str], TenantRouting] = {}
        self._pool_nodes: set[str] = set()  # 共享池的工作節點

    # --- 節點池 ---
    def add_pool_nodes(self, instance_ids: list[str]) -> None:
        """CA 扩容：工作節點加入共享池。"""
        self._pool_nodes.update(instance_ids)

    def remove_pool_nodes(self, instance_ids: list[str]) -> None:
        """CA 縮容：工作節點移出共享池。"""
        self._pool_nodes.difference_update(instance_ids)

    @property
    def pool_node_count(self) -> int:
        return len(self._pool_nodes)

    # --- 路由 ---
    def create_route(
        self,
        tenant: str,
        app: str,
        dedicated: bool = False,
        dedicated_nodes: tuple[str, ...] = (),
        preferred_port: int | None = None,
    ) -> TenantRouting:
        """建立路由：分配埠 → 同號 listener + target group → 註冊節點。"""
        key = (tenant, app)
        if key in self._routes:
            raise PortConflictError(f"route {key} already exists")

        # 容量檢查（R6）
        capacity = available_listeners(self.pool_node_count)
        if self.registry.count() >= capacity:
            raise PoolFullError(
                f"port pool full (capacity={capacity}, used={self.registry.count()}); "
                "請改用專屬方案（dedicated）"
            )

        allocation = self.registry.allocate(tenant, app, preferred=preferred_port)
        route = TenantRouting(
            tenant=tenant,
            app=app,
            port=allocation.port,
            dedicated=dedicated,
            dedicated_nodes=tuple(dedicated_nodes),
        )
        self._routes[key] = route
        self._sync_route(route)
        return route

    def delete_route(self, tenant: str, app: str) -> None:
        """刪除路由：釋放埠、删 listener/target group。"""
        key = (tenant, app)
        route = self._routes.pop(key, None)
        if route is None:
            raise KeyError(f"no route for {key}")
        tg_name = self._tg_name(route)
        try:
            self.nlb.delete_listener(route.port)
        except KeyError:
            pass
        if tg_name in {s.name for s in self.nlb.list_target_groups()}:
            self.nlb.delete_target_group(tg_name)
        self.registry.release(tenant, app)

    def sync_workers(self, tenant: str, app: str) -> dict[str, list[str]]:
        """工作節點增減後重新同步該路由的 target 註冊。"""
        route = self._routes.get((tenant, app))
        if route is None:
            raise KeyError(f"no route for {(tenant, app)}")
        return self._sync_route(route)

    def sync_all_workers(self) -> list[dict[str, list[str]]]:
        """CA 增減節點後，同步所有共享池路由（專屬路由不受影響）。"""
        return [
            self._sync_route(route)
            for route in self._routes.values()
            if not route.dedicated
        ]

    # --- 內部 ---
    def _targets_for(self, route: TenantRouting) -> list[str]:
        if route.dedicated:
            # 專屬方案：只註冊該租戶的專屬節點
            return list(route.dedicated_nodes)
        # 共享池：直接註冊所有工作節點實例
        return sorted(self._pool_nodes)

    def _tg_name(self, route: TenantRouting) -> str:
        return f"tg-{route.tenant}-{route.app}-{route.port}"

    def _sync_route(self, route: TenantRouting) -> dict[str, list[str]]:
        return plan_sync(
            self.nlb,
            desired_port=route.port,
            desired_instances=self._targets_for(route),
            tg_name=self._tg_name(route),
        )