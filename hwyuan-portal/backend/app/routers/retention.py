"""2.23 日誌與稽核保留管理 API（工作包 IN）。

對齊 docs/ops/retention-policy.md §3.6 設計：

- GET   /v1/admin/retention                 目前保留政策（含最後 purge 資訊）
- POST  /v1/admin/retention/policies        建立／修改保留政策（寫 audit_logs）
- PATCH /v1/admin/retention/policies/{cat}  部分修改（含 category 層 legal hold）
- POST  /v1/admin/retention/purge           手動 purge（預設 dry_run=true，只回筆數）
- GET   /v1/admin/audit-logs/export         依條件匯出稽核日誌（JSON／CSV）
- GET／POST／DELETE /v1/admin/legal-holds   legal hold 查詢、設定與解除

全部端點須營運者權限（require_operator）。租戶自身稽核紀錄見 account.py 之
``GET /v1/tenants/me/audit-logs``（§3.6.1，account-deletion 匯出內容之一）。
"""
from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.auth import require_operator
from app.db import get_db
from app.models import RetentionPolicy, Tenant
from app.schemas import Principal
from app.services import retention as svc
from app.services.retention import PurgeError

router = APIRouter(prefix="/v1/admin", tags=["retention"])


class PolicyIn(BaseModel):
    category: str
    retention_days: int | None = None
    delete_method: str = "manual"
    note: str | None = None


class PolicyPatch(BaseModel):
    retention_days: int | None = None
    delete_method: str | None = None
    note: str | None = None
    legal_hold: bool | None = None
    hold_case: str | None = None


class HoldIn(BaseModel):
    case_number: str
    scope_type: str = "tenant"  # tenant | platform
    tenant_id: str | None = None
    note: str | None = None


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def _policy_out(policy: RetentionPolicy, db: Session) -> dict:
    last = svc.last_purge_for(db, policy.category)
    return {
        "id": policy.id,
        "category": policy.category,
        "retention_days": policy.retention_days,
        "delete_method": policy.delete_method,
        "legal_hold": bool(policy.legal_hold),
        "hold_case": policy.hold_case,
        "note": policy.note,
        "updated_by": policy.updated_by,
        "updated_at": _iso(policy.updated_at),
        "last_purge": None
        if last is None
        else {
            "started_at": _iso(last.started_at),
            "finished_at": _iso(last.finished_at),
            "deleted_rows": last.deleted_rows,
            "dry_run": last.dry_run,
        },
    }


def _hold_out(hold) -> dict:
    return {
        "id": hold.id,
        "case_number": hold.case_number,
        "scope_type": hold.scope_type,
        "tenant_id": hold.tenant_id,
        "note": hold.note,
        "created_by": hold.created_by,
        "created_at": _iso(hold.created_at),
        "released_at": _iso(hold.released_at),
        "active": hold.released_at is None,
    }


def _parse_bound(value: str, *, is_end: bool) -> datetime:
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        raise HTTPException(
            status_code=400, detail="since／until 須為 ISO 8601 日期或 datetime"
        )
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    if is_end and len(value.strip()) == 10:
        dt = dt + timedelta(days=1)  # 僅日期：視為該日終（exclusive）
    return dt


# ---------- GET /v1/admin/retention ----------
@router.get("/retention")
def get_retention(
    operator: Principal = Depends(require_operator),
    db: Session = Depends(get_db),
):
    """目前保留政策：各類別之保留期、刪除方式、最後 purge 時間與刪除筆數。"""
    svc.ensure_default_policies(db)
    policies = db.query(RetentionPolicy).order_by(RetentionPolicy.category).all()
    return {"count": len(policies), "policies": [_policy_out(p, db) for p in policies]}


# ---------- POST／PATCH /v1/admin/retention/policies ----------
@router.post("/retention/policies")
def create_or_update_policy(
    body: PolicyIn,
    operator: Principal = Depends(require_operator),
    db: Session = Depends(get_db),
):
    """建立／修改保留政策（依 category upsert）；每次修改寫入 audit_logs。"""
    fields = body.model_fields_set
    try:
        policy = svc.upsert_policy(
            db,
            category=body.category,
            operator=operator.sub,
            retention_days=body.retention_days if "retention_days" in fields else svc.UNSET,
            delete_method=body.delete_method if "delete_method" in fields else svc.UNSET,
            note=body.note if "note" in fields else svc.UNSET,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _policy_out(policy, db)


@router.patch("/retention/policies/{category}")
def patch_policy(
    category: str,
    body: PolicyPatch,
    operator: Principal = Depends(require_operator),
    db: Session = Depends(get_db),
):
    if svc.get_policy(db, category) is None:
        raise HTTPException(status_code=404, detail=f"类别 {category} 不存在")
    fields = body.model_fields_set
    try:
        policy = svc.upsert_policy(
            db,
            category=category,
            operator=operator.sub,
            retention_days=body.retention_days if "retention_days" in fields else svc.UNSET,
            delete_method=body.delete_method if "delete_method" in fields else svc.UNSET,
            note=body.note if "note" in fields else svc.UNSET,
            legal_hold=body.legal_hold if "legal_hold" in fields else svc.UNSET,
            hold_case=body.hold_case if "hold_case" in fields else svc.UNSET,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _policy_out(policy, db)


# ---------- POST /v1/admin/retention/purge ----------
@router.post("/retention/purge")
def trigger_purge(
    category: str = "audit_logs",
    dry_run: bool = True,
    operator: Principal = Depends(require_operator),
    db: Session = Depends(get_db),
):
    """手動觸發一次性 purge。

    預設 ``dry_run=true`` 只回傳將刪除之筆數與範圍，不實際刪除；
    僅 ``delete_method=purge_job`` 的類別（目前僅 audit_logs）可由 API purge，
    其他類別由基礎設施端（compactor／lifecycle）執行刪除。
    """
    try:
        return svc.purge(db, category=category, dry_run=dry_run, operator=operator.sub)
    except PurgeError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


# ---------- GET /v1/admin/audit-logs/export ----------
@router.get("/audit-logs/export")
def export_audit_logs(
    format: str = "json",
    tenant_id: str | None = None,
    action: str | None = None,
    actor: str | None = None,
    since: str | None = None,
    until: str | None = None,
    limit: int = 1000,
    operator: Principal = Depends(require_operator),
    db: Session = Depends(get_db),
):
    """依條件（時間範圍、租戶、action）匯出稽核日誌，供法律程序與外部稽核。"""
    if format not in ("json", "csv"):
        raise HTTPException(status_code=400, detail="format 须为 json 或 csv")
    rows = svc.export_audit_logs(
        db,
        tenant_id=tenant_id,
        action=action,
        actor=actor,
        since=_parse_bound(since, is_end=False) if since else None,
        until=_parse_bound(until, is_end=True) if until else None,
        limit=limit,
    )
    if format == "json":
        return {"count": len(rows), "logs": rows}

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["id", "tenant_id", "actor", "action", "target", "detail", "created_at"])
    for row in rows:
        writer.writerow(
            [
                row["id"],
                row["tenant_id"] or "",
                row["actor"],
                row["action"],
                row["target"] or "",
                json.dumps(row["detail"], ensure_ascii=False),
                row["created_at"] or "",
            ]
        )
    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=audit-logs-export.csv"},
    )


# ---------- /v1/admin/legal-holds ----------
@router.get("/legal-holds")
def list_legal_holds(
    include_released: bool = True,
    operator: Principal = Depends(require_operator),
    db: Session = Depends(get_db),
):
    holds = svc.list_legal_holds(db, include_released=include_released)
    return {"count": len(holds), "holds": [_hold_out(h) for h in holds]}


@router.post("/legal-holds")
def create_legal_hold(
    body: HoldIn,
    operator: Principal = Depends(require_operator),
    db: Session = Depends(get_db),
):
    """設定 legal hold（案號、範圍、起始日）；生效中暫停自動刪除。"""
    if body.scope_type == "tenant":
        if not body.tenant_id or (
            db.query(Tenant).filter(Tenant.id == body.tenant_id).one_or_none() is None
        ):
            raise HTTPException(status_code=404, detail="租户不存在")
    try:
        hold = svc.add_legal_hold(
            db,
            case_number=body.case_number,
            operator=operator.sub,
            scope_type=body.scope_type,
            tenant_id=body.tenant_id,
            note=body.note,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _hold_out(hold)


@router.delete("/legal-holds/{hold_id}")
def release_legal_hold(
    hold_id: str,
    operator: Principal = Depends(require_operator),
    db: Session = Depends(get_db),
):
    """解除 legal hold；解除後，超過保留期之資料於下次 purge 刪除。"""
    try:
        hold = svc.release_legal_hold(db, hold_id, operator.sub)
    except ValueError as exc:
        message = str(exc)
        code = 404 if "不存在" in message else 409
        raise HTTPException(status_code=code, detail=message) from exc
    return _hold_out(hold)