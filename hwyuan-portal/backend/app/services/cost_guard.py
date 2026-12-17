"""2.26 每租戶成本保護：出網流量上限、連接埠數上限、單月費用異常偵測。

三類檢查（可由 cron / billing-worker 週期呼叫）：

- ``check_egress``  ：租戶本月出網流量（GB）超過上限 → PAUSE
- ``check_ports``   ：租戶開啟的連接埠數超過上限 → PAUSE
- ``check_monthly_cost``：租戶本月累計費用超過閾值 → PAUSE 並通知

設計要點（對齊 suspension.py 的 process-local 风格）：

- 決策結果以 ``CostGuardDecision`` 表示：``ALLOW`` 或 ``PAUSE``，
  附帶觸發原因（``reasons``）與要發送的租戶通知（``notifications``）。
- ``notify`` callback 讓上層（events / notifications 服務）接手實際Sending；
  未提供時只把通知寫进 record，方便測試與審計。
- 設定以 ``CostGuardConfig`` dataclass 集中管理，可 per-tenant 覆寫。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Callable


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class GuardAction(str, Enum):
    ALLOW = "allow"
    PAUSE = "pause"


@dataclass
class CostGuardConfig:
    """每租戶成本保護設定（含預設值）。"""

    monthly_egress_limit_gb: float = 100.0     # 出網流量上限（GB/月）
    max_open_ports: int = 20                    # 同時開啟連接埠數上限
    monthly_cost_threshold: float = 500.0       # 單月費用異常閾值（元）
    currency: str = "TWD"
    enabled: bool = True


@dataclass
class GuardRecord:
    """單租戶的保護狀態（process-local）。"""

    tenant_id: str
    paused: bool = False
    pause_reasons: list[str] = field(default_factory=list)
    notifications: list[str] = field(default_factory=list)
    last_decision: GuardAction | None = None
    updated_at: datetime = field(default_factory=_utcnow)


NotifyFn = Callable[[str, str], None]


@dataclass
class CostGuardDecision:
    """一次檢查的決策結果。"""

    tenant_id: str
    action: GuardAction
    reasons: list[str] = field(default_factory=list)
    notifications: list[str] = field(default_factory=list)


class CostGuardService:
    """成本保護入口。``check_*`` 為唯一推进入口（可週期呼叫）。"""

    def __init__(
        self,
        config: CostGuardConfig | None = None,
        notify: NotifyFn | None = None,
    ) -> None:
        self.config = config or CostGuardConfig()
        self._notify = notify
        self._records: dict[str, GuardRecord] = {}

    # -- public -----------------------------------------------------------

    def record_for(self, tenant_id: str) -> GuardRecord:
        rec = self._records.get(tenant_id)
        if rec is None:
            rec = GuardRecord(tenant_id=tenant_id)
            self._records[tenant_id] = rec
        return rec

    def all_records(self) -> list[GuardRecord]:
        """所有租户之保护记录（工作包 IN：operator 查询 API 用）。"""
        return list(self._records.values())

    def check_egress(self, tenant_id: str, used_gb: float) -> CostGuardDecision:
        """出網流量超過上限 → PAUSE。"""
        rec = self.record_for(tenant_id)
        if not self.config.enabled or rec.paused:
            return self._decide(rec, GuardAction.ALLOW, [])
        reasons = []
        if used_gb > self.config.monthly_egress_limit_gb:
            reasons.append(
                f"出網流量 {used_gb:g}GB 超過上限 "
                f"{self.config.monthly_egress_limit_gb:g}GB"
            )
        return self._apply(rec, reasons)

    def check_ports(self, tenant_id: str, open_ports: int) -> CostGuardDecision:
        """開啟連接埠數超過上限 → PAUSE。"""
        rec = self.record_for(tenant_id)
        if not self.config.enabled or rec.paused:
            return self._decide(rec, GuardAction.ALLOW, [])
        reasons = []
        if open_ports > self.config.max_open_ports:
            reasons.append(
                f"開啟連接埠數 {open_ports} 超過上限 {self.config.max_open_ports}"
            )
        return self._apply(rec, reasons)

    def check_monthly_cost(self, tenant_id: str, month_cost: float) -> CostGuardDecision:
        """單月費用超過閾值 → PAUSE 並通知（費用異常）。"""
        rec = self.record_for(tenant_id)
        if not self.config.enabled or rec.paused:
            return self._decide(rec, GuardAction.ALLOW, [])
        reasons = []
        if month_cost > self.config.monthly_cost_threshold:
            reasons.append(
                f"單月費用 {month_cost:g}{self.config.currency} 超過閾值 "
                f"{self.config.monthly_cost_threshold:g}{self.config.currency}"
            )
        return self._apply(rec, reasons, notify_tenant=True)

    def resume(self, tenant_id: str) -> GuardRecord:
        """人工/帳務恢復：解除 PAUSE 並清空原因。"""
        rec = self.record_for(tenant_id)
        rec.paused = False
        rec.pause_reasons = []
        rec.last_decision = GuardAction.ALLOW
        rec.updated_at = _utcnow()
        return rec

    # -- internal ----------------------------------------------------------

    def _decide(
        self, rec: GuardRecord, action: GuardAction, reasons: list[str]
    ) -> CostGuardDecision:
        rec.last_decision = action
        rec.updated_at = _utcnow()
        return CostGuardDecision(
            tenant_id=rec.tenant_id, action=action, reasons=list(reasons)
        )

    def _apply(
        self,
        rec: GuardRecord,
        reasons: list[str],
        notify_tenant: bool = False,
    ) -> CostGuardDecision:
        if not reasons:
            return self._decide(rec, GuardAction.ALLOW, [])
        rec.paused = True
        rec.pause_reasons = list(reasons)
        rec.updated_at = _utcnow()
        notifications = [f"[cost-guard] 租戶 {rec.tenant_id} 已暫停：{r}" for r in reasons]
        rec.notifications.extend(notifications)
        if self._notify is not None:
            for msg in notifications:
                self._notify(rec.tenant_id, msg)
        return CostGuardDecision(
            tenant_id=rec.tenant_id,
            action=GuardAction.PAUSE,
            reasons=list(reasons),
            notifications=notifications,
        )
