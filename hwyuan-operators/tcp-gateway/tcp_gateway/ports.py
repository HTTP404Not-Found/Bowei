"""埠分配表：登記、釋放、重用（純記憶體）。

埠範圍採 Kubernetes NodePort 預設範圍 30000–32767。
"""

from __future__ import annotations

from dataclasses import dataclass, field

NODEPORT_MIN = 30000
NODEPORT_MAX = 32767


@dataclass(frozen=True)
class PortAllocation:
    """一筆已登記的埠分配。"""

    port: int
    tenant: str
    app: str
    protocol: str = "TCP"


@dataclass
class PortRegistry:
    """埠分配表。"""

    _allocations: dict[int, PortAllocation] = field(default_factory=dict)
    _by_owner: dict[tuple[str, str], int] = field(default_factory=dict)
    _released: list[int] = field(default_factory=list)  # 释放池（FIFO 重用）

    def is_available(self, port: int) -> bool:
        if not (NODEPORT_MIN <= port <= NODEPORT_MAX):
            return False
        return port not in self._allocations

    def allocate(self, tenant: str, app: str, preferred: int | None = None) -> PortAllocation:
        """分配一個埠。preferred 不可用時自動向後尋找；找不到拋 ValueError。"""
        key = (tenant, app)
        if key in self._by_owner:
            raise ValueError(f"tenant/app {key} already has port {self._by_owner[key]}")
        if preferred is not None and self.is_available(preferred):
            return self._register(preferred, tenant, app)
        # 先從释放池取（重用）
        while self._released:
            port = self._released.pop(0)
            if self.is_available(port):
                return self._register(port, tenant, app)
        # 掃描：有偏好埠時從偏好埠向後找，否則從範圍起點
        start = preferred if preferred is not None else NODEPORT_MIN
        for port in range(start, NODEPORT_MAX + 1):
            if self.is_available(port):
                return self._register(port, tenant, app)
        # 偏好埠之後沒有空間時，回头掃描範圍前段
        if preferred is not None:
            for port in range(NODEPORT_MIN, preferred):
                if self.is_available(port):
                    return self._register(port, tenant, app)
        raise ValueError("port pool exhausted")

    def release(self, tenant: str, app: str) -> PortAllocation:
        """釋放某 tenant/app 的埠，放回释放池供重用。"""
        key = (tenant, app)
        port = self._by_owner.pop(key, None)
        if port is None:
            raise KeyError(f"no allocation for {key}")
        allocation = self._allocations.pop(port)
        self._released.append(port)
        return allocation

    def get(self, tenant: str, app: str) -> PortAllocation | None:
        port = self._by_owner.get((tenant, app))
        return self._allocations.get(port) if port is not None else None

    def count(self) -> int:
        return len(self._allocations)

    def _register(self, port: int, tenant: str, app: str) -> PortAllocation:
        allocation = PortAllocation(port=port, tenant=tenant, app=app)
        self._allocations[port] = allocation
        self._by_owner[(tenant, app)] = port
        return allocation