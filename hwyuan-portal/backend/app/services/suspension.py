"""1.46 欠費停機與恢復：狀態機 + 停機執行（縮 0、撤路由）+ 恢復。

狀態流（對齊 hwyuan-operators/billing-worker 的語意）：

    ACTIVE --餘額<=0--> LOW_BALANCE --再檢查--> GRACE_PERIOD
    GRACE_PERIOD --寬限期(預設72h)到期--> SUSPENDED（apps 縮到 0、撤除 subdomain 路由）
    任何狀態 --儲值使餘額>0--> ACTIVE（恢復原 replicas 與 subdomain）

- 通知：狀態轉換會寫入租戶的 ``notifications`` 清單並留下 AuditLog。
- 停機執行：``_suspend`` 快照各 app 的 replicas/subdomain 後縮到 0、撤路由；
  ``_resume`` 從快照還原。叢集實際下達由 operators 端接手（本服務负责入口與記錄）。
- 狀態以記憶體 record 保存（process-local）；正式部署可換成 Redis/DB 後端，介面不變。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum

from sqlalchemy.orm import Session

from app.models import App, AuditLog, Tenant


class BillingState(str, Enum):
    ACTIVE = "active"
    LOW_BALANCE = "low_balance"
    GRACE_PERIOD = "grace_period"
    SUSPENDED = "suspended"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class TenantSuspension:
    tenant_id: str
    state: BillingState = BillingState.ACTIVE
    grace_started_at: datetime | None = None
    suspended_at: datetime | None = None
    # 停機前快照：{app_id: (replicas, subdomain)}，恢復時還原
    replicas_snapshot: dict[str, tuple[int, str | None]] = field(default_factory=dict)
    notifications: list[str] = field(default_factory=list)


class SuspensionService:
    """欠費狀態機。``check`` 為唯一推进入口（可由 cron/billing-worker 週期呼叫）。"""

    def __init__(self, grace_hours: int = 72) -> None:
        self.grace_hours = grace_hours
        self._records: dict[str, TenantSuspension] = {}

    # -- public -----------------------------------------------------------

    def record_for(self, tenant_id: str) -> TenantSuspension:
        rec = self._records.get(tenant_id)
        if rec is None:
            rec = TenantSuspension(tenant_id=tenant_id)
            self._records[tenant_id] = rec
        return rec

    def grace_deadline(self, tenant_id: str) -> datetime | None:
        rec = self._records.get(tenant_id)
        if rec is None or rec.grace_started_at is None:
            return None
        return rec.grace_started_at + timedelta(hours=self.grace_hours)

    def check(self, db: Session, tenant: Tenant, now: datetime | None = None) -> BillingState:
        """依錢包餘額推进狀態，回傳最新狀態。"""
        now = now or _utcnow()
        if tenant.wallet is None:
            raise ValueError("租戶錢包尚未建立")
        rec = self.record_for(tenant.id)
        balance = tenant.wallet.balance_cents

        if balance > 0:
            return self._resume(db, tenant, rec, now)

        if rec.state is BillingState.ACTIVE:
            rec.state = BillingState.LOW_BALANCE
            self._notify(db, tenant, rec, "low_balance_notice")
        elif rec.state is BillingState.LOW_BALANCE:
            rec.state = BillingState.GRACE_PERIOD
            rec.grace_started_at = now
            self._notify(db, tenant, rec, "grace_period_notice")
        elif rec.state is BillingState.GRACE_PERIOD:
            deadline = rec.grace_started_at + timedelta(hours=self.grace_hours)
            if now >= deadline:
                self._suspend(db, tenant, rec, now)
        # SUSPENDED：已停機，等待儲值恢復
        return rec.state

    # -- transitions ------------------------------------------------------

    def _notify(self, db: Session, tenant: Tenant, rec: TenantSuspension, notice: str) -> None:
        rec.notifications.append(notice)
        db.add(
            AuditLog(
                tenant_id=tenant.id,
                actor="system",
                action="billing.notify",
                target=rec.state.value,
                detail={"notice": notice},
            )
        )
        db.commit()

    def _suspend(self, db: Session, tenant: Tenant, rec: TenantSuspension, now: datetime) -> None:
        rec.state = BillingState.SUSPENDED
        rec.suspended_at = now
        rec.replicas_snapshot = {}
        for app in db.query(App).filter(
            App.tenant_id == tenant.id, App.deleted_at.is_(None)
        ).all():
            rec.replicas_snapshot[app.id] = (app.replicas, app.subdomain)
            app.replicas = 0
            app.subdomain = None  # 撤除路由
        db.commit()
        self._notify(db, tenant, rec, "suspended_notice")

    def _resume(self, db: Session, tenant: Tenant, rec: TenantSuspension, now: datetime) -> BillingState:
        if rec.state is BillingState.ACTIVE:
            return rec.state
        # 還原停機快照
        for app in db.query(App).filter(
            App.tenant_id == tenant.id, App.deleted_at.is_(None)
        ).all():
            if app.id in rec.replicas_snapshot:
                replicas, subdomain = rec.replicas_snapshot[app.id]
                app.replicas = replicas
                app.subdomain = subdomain
        rec.replicas_snapshot = {}
        rec.state = BillingState.ACTIVE
        rec.grace_started_at = None
        rec.suspended_at = None
        db.commit()
        self._notify(db, tenant, rec, "resumed_notice")
        return rec.state
