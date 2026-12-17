"""Tenant usage aggregation (task 2.5).

Aggregates ``usage_records`` (metering rows written by the billing/metering
pipeline, task 1.43b) per tenant and per app, and estimates cost from the
tenant's plan base price plus usage-derived cost. When no usage records
exist the summary still renders (zeros) so the dashboard has a stable
contract.

No live cluster metrics are fetched here; the portal reads its own DB only.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models import App, Plan, Tenant, UsageRecord


def summarize_tenant(
    db: Session,
    tenant: Tenant,
    period_start: datetime | None = None,
    period_end: datetime | None = None,
) -> dict:
    q = db.query(UsageRecord).filter(UsageRecord.tenant_id == tenant.id)
    if period_start is not None:
        q = q.filter(UsageRecord.period_end >= period_start)
    if period_end is not None:
        q = q.filter(UsageRecord.period_start <= period_end)
    records = q.all()

    totals = {
        "cpu_core_hours": round(sum(r.cpu_core_hours for r in records), 3),
        "memory_gb_hours": round(sum(r.memory_gb_hours for r in records), 3),
        "storage_gb_hours": round(sum(r.storage_gb_hours for r in records), 3),
        "network_gb": round(sum(r.network_gb for r in records), 3),
        "cost_cents": int(sum(r.cost_cents for r in records)),
    }

    per_app: dict[str, dict] = {}
    for r in records:
        if r.app_id is None:
            continue
        entry = per_app.setdefault(
            r.app_id,
            {
                "app_id": r.app_id,
                "app_name": "",
                "cpu_core_hours": 0.0,
                "memory_gb_hours": 0.0,
                "storage_gb_hours": 0.0,
                "network_gb": 0.0,
                "cost_cents": 0,
            },
        )
        entry["cpu_core_hours"] += r.cpu_core_hours
        entry["memory_gb_hours"] += r.memory_gb_hours
        entry["storage_gb_hours"] += r.storage_gb_hours
        entry["network_gb"] += r.network_gb
        entry["cost_cents"] += r.cost_cents

    apps = []
    for app_id, entry in sorted(per_app.items()):
        app = db.query(App).filter(App.id == app_id).one_or_none()
        entry["app_name"] = app.name if app else "(已刪除)"
        entry["cpu_core_hours"] = round(entry["cpu_core_hours"], 3)
        entry["memory_gb_hours"] = round(entry["memory_gb_hours"], 3)
        entry["storage_gb_hours"] = round(entry["storage_gb_hours"], 3)
        entry["network_gb"] = round(entry["network_gb"], 3)
        apps.append(entry)

    plan = None
    if tenant.plan_id:
        plan = db.query(Plan).filter(Plan.id == tenant.plan_id).one_or_none()

    plan_base = int(plan.price_cents) if plan else 0
    now = datetime.now(timezone.utc)
    # Default window: current calendar month (stable contract for the UI).
    default_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    default_end = now
    return {
        "tenant_id": tenant.id,
        "period_start": period_start
        or min((r.period_start for r in records), default=default_start),
        "period_end": period_end
        or max((r.period_end for r in records), default=default_end),
        "totals": totals,
        "apps": apps,
        "plan_code": plan.code if plan else None,
        "plan_base_price_cents": plan_base,
        "estimated_total_cents": plan_base + totals["cost_cents"],
    }
