"""欠費狀態機：餘額不足 → 通知 → 寬限期 → 停機 → 儲值恢復。

狀態：
- ACTIVE：正常計費
- LOW_BALANCE：餘額不足，已通知租戶
- GRACE_PERIOD：寬限期內（預設 72 小時），仍可儲值恢復
- SUSPENDED：寬限期結束，應用縮到 0 並撤除路由（停機）

恢复：任何状态下儲值使餘額 > 0 → ACTIVE。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from enum import Enum
from typing import Callable

D = Decimal


class BillingState(Enum):
    ACTIVE = "active"
    LOW_BALANCE = "low_balance"
    GRACE_PERIOD = "grace_period"
    SUSPENDED = "suspended"


@dataclass
class BillingStateMachine:
    """欠費狀態機。on_suspend / on_resume 由呼叫端注入（縮到 0、撤路由等）。"""

    state: BillingState = BillingState.ACTIVE
    grace_hours: int = 72
    grace_started_at: datetime | None = None
    notifications_sent: list[str] = field(default_factory=list)
    suspended_at: datetime | None = None
    on_suspend: Callable[[], None] | None = None
    on_resume: Callable[[], None] | None = None

    def check_balance(self, balance: Decimal, now: datetime) -> BillingState:
        """依餘額推進狀態。回傳最新狀態。"""
        if balance > 0:
            return self._resume(now)
        return self._insufficient(now)

    def _insufficient(self, now: datetime) -> BillingState:
        if self.state is BillingState.ACTIVE:
            self.state = BillingState.LOW_BALANCE
            self.notifications_sent.append("low_balance_notice")
        elif self.state is BillingState.LOW_BALANCE:
            # 進入寬限期
            self.state = BillingState.GRACE_PERIOD
            self.grace_started_at = now
            self.notifications_sent.append("grace_period_notice")
        elif self.state is BillingState.GRACE_PERIOD:
            deadline = self.grace_started_at + timedelta(hours=self.grace_hours)
            if now >= deadline:
                self._suspend(now)
        return self.state

    def _suspend(self, now: datetime) -> None:
        self.state = BillingState.SUSPENDED
        self.suspended_at = now
        self.notifications_sent.append("suspended_notice")
        if self.on_suspend:
            self.on_suspend()

    def _resume(self, now: datetime) -> BillingState:
        if self.state is not BillingState.ACTIVE:
            self.state = BillingState.ACTIVE
            self.grace_started_at = None
            self.suspended_at = None
            self.notifications_sent.append("resumed_notice")
            if self.on_resume:
                self.on_resume()
        return self.state

    @property
    def grace_deadline(self) -> datetime | None:
        if self.grace_started_at is None:
            return None
        return self.grace_started_at + timedelta(hours=self.grace_hours)