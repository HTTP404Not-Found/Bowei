"""2.26 每租戶成本保護 API 接線（工作包 IN）。

``app/services/cost_guard.py`` 提供三類檢查（出網流量、開啟連接埠、單月費用
異常）；正式部署由 billing-worker／cron 週期呼叫。本 router 提供營運者入口：

- GET  /v1/admin/cost-guard                    目前設定與各租戶保護狀態
- POST /v1/admin/cost-guard/check              手動檢查（至少提供一項指標）；PAUSE 寫 audit_logs
- POST /v1/admin/cost-guard/{tenant_id}/resume 人工／帳務恢復

狀態為 process-local（與服務設計一致）；正式部署可換成 Redis／DB 後端，介面不變。
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.auth import require_operator
from app.db import get_db
from app.models import AuditLog, Tenant, UsageRecord
from app.schemas import Principal
from app.services.cost_guard import CostGuardService, GuardAction

router = APIRouter(prefix="/v1/admin/cost-guard", tags=["cost-guard"])

_service: CostGuardService | None = None


def get_cost_guard_service() -> CostGuardService:
    global _service
    if _service is None:
        _service = CostGuardService()
    return _service


def set_cost_guard_service(service: CostGuardService | None) -> None:
    """注入／重設服務實例（測試用）。"""
    global _service
    _service = service


class CheckIn(BaseModel):
    tenant_id: str
    used_gb: float | None = None     # 本月出網流量（GB）
    open_ports: int | None = None    # 目前開啟連接埠數
    month_cost: float | None = None  # 本月累計費用


def _record_out(rec) -> dict:
    return {
        "tenant_id": rec.tenant_id,
        "paused": rec.paused,
        "pause_reasons": list(rec.pause_reasons),
        "last_decision": rec.last_decision.value if rec.last_decision else None,
        "notifications": list(rec.notifications),
        "updated_at": rec.updated_at.isoformat() if rec.updated_at else None,
    }


@router.get("")
def get_guard(
    operator: Principal = Depends(require_operator),
    service: CostGuardService = Depends(get_cost_guard_service),
):
    cfg = service.config
    return {
        "config": {
            "monthly_egress_limit_gb": cfg.monthly_egress_limit_gb,
            "max_open_ports": cfg.max_open_ports,
            "monthly_cost_threshold": cfg.monthly_cost_threshold,
            "currency": cfg.currency,
            "enabled": cfg.enabled,
        },
        "records": [_record_out(r) for r in service.all_records()],
    }


@router.post("/check")
def run_check(
    body: CheckIn,
    operator: Principal = Depends(require_operator),
    db: Session = Depends(get_db),
    service: CostGuardService = Depends(get_cost_guard_service),
):
    """執行成本保護檢查；任一項超過上限 → PAUSE 並寫 audit_logs。"""
    tenant = db.query(Tenant).filter(Tenant.id == body.tenant_id).one_or_none()
    if tenant is None:
        raise HTTPException(status_code=404, detail="租户不存在")

    checks: list[tuple[str, object]] = []
    if body.used_gb is not None:
        checks.append(("egress", service.check_egress(tenant.id, body.used_gb)))
    if body.open_ports is not None:
        checks.append(("ports", service.check_ports(tenant.id, body.open_ports)))
    if body.month_cost is not None:
        checks.append(("monthly_cost", service.check_monthly_cost(tenant.id, body.month_cost)))
    if not checks:
        raise HTTPException(
            status_code=400,
            detail="至少须提供一项检查指标（used_gb／open_ports／month_cost）",
        )

    paused = any(decision.action is GuardAction.PAUSE for _, decision in checks)
    reasons = [r for _, decision in checks for r in decision.reasons]
    if paused:
        db.add(
            AuditLog(
                tenant_id=tenant.id,
                actor=operator.sub,
                action="cost_guard.pause",
                target=tenant.namespace,
                detail={"reasons": reasons},
            )
        )
        db.commit()

    return {
        "tenant_id": tenant.id,
        "paused": paused,
        "reasons": reasons,
        "decisions": [
            {
                "check": name,
                "action": decision.action.value,
                "reasons": list(decision.reasons),
                "notifications": list(decision.notifications),
            }
            for name, decision in checks
        ],
    }


class UsageCheckIn(BaseModel):
    tenant_id: str


@router.post("/check-from-usage")
def check_from_usage(
    body: UsageCheckIn,
    operator: Principal = Depends(require_operator),
    db: Session = Depends(get_db),
    service: CostGuardService = Depends(get_cost_guard_service),
):
    """以計量管線（usage_records）本月累計數據執行成本保護檢查。

    UA8（2.26）補 cost-protection.md §7「數據源未接入」缺口：出網流量
    與累計費用直接取自 usage_records（1.43b 計量管線），不再要求呼叫端
    自帶指標。cost_cents 單位為「分」，換算為 config.currency 主單位
    （元）後與 monthly_cost_threshold 比較。PAUSE 時寫 audit_logs。
    """
    tenant = db.query(Tenant).filter(Tenant.id == body.tenant_id).one_or_none()
    if tenant is None:
        raise HTTPException(status_code=404, detail="租户不存在")

    now = datetime.now(timezone.utc)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    records = (
        db.query(UsageRecord)
        .filter(UsageRecord.tenant_id == tenant.id, UsageRecord.period_end >= month_start)
        .all()
    )
    used_gb = round(sum(float(r.network_gb or 0.0) for r in records), 3)
    month_cost = round(sum(int(r.cost_cents or 0) for r in records) / 100.0, 2)

    checks = [
        ("egress", service.check_egress(tenant.id, used_gb)),
        ("monthly_cost", service.check_monthly_cost(tenant.id, month_cost)),
    ]
    paused = any(decision.action is GuardAction.PAUSE for _, decision in checks)
    reasons = [r for _, decision in checks for r in decision.reasons]
    if paused:
        db.add(
            AuditLog(
                tenant_id=tenant.id,
                actor=operator.sub,
                action="cost_guard.pause",
                target=tenant.namespace,
                detail={
                    "reasons": reasons,
                    "source": "usage_records",
                    "period_start": month_start.isoformat(),
                    "used_gb": used_gb,
                    "month_cost": month_cost,
                },
            )
        )
        db.commit()

    return {
        "tenant_id": tenant.id,
        "source": "usage_records",
        "period_start": month_start.isoformat(),
        "used_gb": used_gb,
        "month_cost": month_cost,
        "currency": service.config.currency,
        "paused": paused,
        "reasons": reasons,
        "decisions": [
            {
                "check": name,
                "action": decision.action.value,
                "reasons": list(decision.reasons),
                "notifications": list(decision.notifications),
            }
            for name, decision in checks
        ],
    }


@router.post("/{tenant_id}/resume")
def resume_guard(
    tenant_id: str,
    operator: Principal = Depends(require_operator),
    db: Session = Depends(get_db),
    service: CostGuardService = Depends(get_cost_guard_service),
):
    """人工／帳務恢復：解除 PAUSE（叢集端實際恢復由 operators 接手）。"""
    tenant = db.query(Tenant).filter(Tenant.id == tenant_id).one_or_none()
    if tenant is None:
        raise HTTPException(status_code=404, detail="租户不存在")
    before = service.record_for(tenant_id)
    previous = {"paused": before.paused, "reasons": list(before.pause_reasons)}
    rec = service.resume(tenant_id)
    db.add(
        AuditLog(
            tenant_id=tenant.id,
            actor=operator.sub,
            action="cost_guard.resume",
            target=tenant.namespace,
            detail={"previous": previous},
        )
    )
    db.commit()
    return _record_out(rec)