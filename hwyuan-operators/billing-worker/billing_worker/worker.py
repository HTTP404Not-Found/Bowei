"""BillingWorker：把預估扣款、對帳、狀態機串成可測試的 worker。

- estimate_tick()：每 5 分鐘呼叫一次，依 requests 預估扣款並入帳
- reconcile_tick(hour)：每小時呼叫一次，以 OpenCost 實際成本補差額
- topup(amount)：儲值；餘額轉正時狀態機恢復
- 欠費時由狀態機決定是否停機（on_suspend 回調：縮到 0、撤路由）
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Callable

from .rates import RateCard, estimate_for_period, estimate_hourly_rate
from .reconcile import MockOpenCostClient, OpenCostClient, reconcile_hour
from .state import BillingState, BillingStateMachine

D = Decimal


@dataclass
class LedgerEntry:
    """一筆帳務紀錄。"""

    at: datetime
    kind: str  # estimate | reconcile | topup
    amount: Decimal
    balance_after: Decimal
    note: str = ""


@dataclass
class TenantBilling:
    """一個租戶的計費狀態。"""

    tenant: str
    namespace: str
    balance: Decimal
    cpu_cores: Decimal
    mem_gb: Decimal
    replicas: int
    gpu: Decimal = D("0")
    dedicated_instances: int = 0
    last_estimate_at: datetime | None = None


class BillingWorker:
    """billing-worker 主體（mock OpenCost，無真實網路呼叫）。"""

    ESTIMATE_INTERVAL = timedelta(minutes=5)

    def __init__(
        self,
        opencost: OpenCostClient | None = None,
        card: RateCard | None = None,
    ) -> None:
        self.opencost = opencost or MockOpenCostClient()
        self.card = card or RateCard()
        self.tenants: dict[str, TenantBilling] = {}
        self.ledger: list[LedgerEntry] = []
        self.machines: dict[str, BillingStateMachine] = {}
        self.scale_down_hooks: dict[str, list[Callable[[], None]]] = {}

    # --- 註冊 ---
    def register_tenant(self, tb: TenantBilling) -> None:
        self.tenants[tb.tenant] = tb
        self.machines[tb.tenant] = BillingStateMachine(
            grace_hours=72,
            on_suspend=lambda t=tb.tenant: self._suspend(t),
            on_resume=lambda t=tb.tenant: self._resume(t),
        )
        self.scale_down_hooks[tb.tenant] = []

    def on_scale_down(self, tenant: str, hook: Callable[[], None]) -> None:
        """註冊停機 hook（縮到 0 副本、撤除路由）。"""
        self.scale_down_hooks.setdefault(tenant, []).append(hook)

    # --- 每 5 分鐘：預估扣款 ---
    def estimate_tick(self, now: datetime) -> list[LedgerEntry]:
        entries = []
        for tb in self.tenants.values():
            hourly = estimate_hourly_rate(tb.cpu_cores, tb.mem_gb, tb.replicas, tb.gpu, self.card)
            amount = estimate_for_period(hourly, 5, tb.dedicated_instances, self.card)
            tb.balance -= amount
            tb.last_estimate_at = now
            entry = LedgerEntry(
                at=now, kind="estimate", amount=-amount,
                balance_after=tb.balance,
                note=f"{tb.tenant} 5min estimate",
            )
            self.ledger.append(entry)
            entries.append(entry)
            self._advance_state(tb, now)
        return entries

    # --- 每小時：OpenCost 對帳 ---
    def reconcile_tick(self, hour: str, now: datetime) -> list[LedgerEntry]:
        entries = []
        for tb in self.tenants.values():
            # 該小時的預估總額 = 12 個 5 分鐘區間
            hourly_est = estimate_for_period(
                estimate_hourly_rate(tb.cpu_cores, tb.mem_gb, tb.replicas, tb.gpu, self.card),
                60, tb.dedicated_instances, self.card,
            )
            result = reconcile_hour(self.opencost, tb.namespace, hour, hourly_est, tb.balance)
            tb.balance = result.balance_after
            entry = LedgerEntry(
                at=now, kind="reconcile", amount=result.adjustment,
                balance_after=tb.balance,
                note=f"{tb.tenant} reconcile {hour}: est={hourly_est} actual={result.actual}",
            )
            self.ledger.append(entry)
            entries.append(entry)
            self._advance_state(tb, now)
        return entries

    # --- 儲值 ---
    def topup(self, tenant: str, amount: Decimal, now: datetime) -> LedgerEntry:
        tb = self.tenants[tenant]
        tb.balance += amount
        entry = LedgerEntry(at=now, kind="topup", amount=amount, balance_after=tb.balance)
        self.ledger.append(entry)
        self.machines[tenant].check_balance(tb.balance, now)
        return entry

    # --- 狀態推進 ---
    def _advance_state(self, tb: TenantBilling, now: datetime) -> None:
        self.machines[tb.tenant].check_balance(tb.balance, now)

    def _suspend(self, tenant: str) -> None:
        for hook in self.scale_down_hooks.get(tenant, []):
            hook()

    def _resume(self, tenant: str) -> None:
        pass  # 恢复由呼叫端（app-reconciler）重建副本與路由