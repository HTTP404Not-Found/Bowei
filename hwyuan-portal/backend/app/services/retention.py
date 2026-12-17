"""2.23 日誌與稽核保留服務（工作包 IN）。

對齊 docs/ops/retention-policy.md §3.6 設計。注意：所有預設保留期皆為
【推定】值（§2 表），法規需求仍待確認（§7），不得对外承諾合規年限。

API 層只實作 ``audit_logs`` 類別的 DB purge（delete_method=purge_job）；
其他類別（Loki compactor、S3 lifecycle、CloudWatch retention 等）由基礎設施
端執行刪除，本服務只管理政策、記錄 purge run 與 legal hold。
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.models import AuditLog, LegalHold, PurgeRun, RetentionPolicy, Tenant

# (category, retention_days, delete_method, note) — 对应 retention-policy.md §2 表，皆【推定】
DEFAULT_POLICIES: tuple[tuple[str, int | None, str, str], ...] = (
    ("loki_tenant", 30, "compactor", "租戶應用日誌（Loki，S3 後端）【推定】"),
    ("loki_platform", 30, "compactor", "平台元件日誌（Loki）【推定】"),
    ("flow_logs", 90, "lifecycle", "VPC Flow Logs（S3 lifecycle）【推定】"),
    ("dns_logs", 90, "log_retention", "DNS 查詢日誌（CloudWatch/Resolver）【推定】"),
    ("cloudtrail", 365, "lifecycle", "CloudTrail 管理事件（S3 為準）【推定】"),
    ("audit_logs", 365, "purge_job", "平台操作稽核 audit_logs【推定】"),
    ("billing", None, "manual", "計量／帳務紀錄：不自動刪除（待法務／會計確認）"),
    ("ebs_snapshot", 7, "lifecycle", "EBS 資料卷快照（DLM）【推定】"),
    ("rds_backup", 7, "lifecycle", "RDS 自動備份【推定】"),
    ("ecr_repo", 30, "lifecycle", "ECR 未拉取映像 repo【天數待確認】"),
    ("tenant_backup", None, "manual", "租戶自助備份：保留期待定"),
)

DELETE_METHODS = {"compactor", "lifecycle", "log_retention", "purge_job", "manual"}
PURGEABLE_METHOD = "purge_job"

#: upsert 時「未提供欄位」的哨兵值（與「提供 None」區隔）
UNSET = object()
_UNSET = UNSET


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class PurgeError(Exception):
    """purge 前置條件不成立；携带 HTTP 狀態碼供 router 轉譯。"""

    def __init__(self, status_code: int, detail: str) -> None:
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


# ---------- 政策 ----------

def ensure_default_policies(db: Session) -> int:
    """补齐缺少的預設政策（§2 表）；idempotent，回傳新增筆數。"""
    existing = {p.category for p in db.query(RetentionPolicy).all()}
    added = 0
    for category, days, method, note in DEFAULT_POLICIES:
        if category in existing:
            continue
        db.add(
            RetentionPolicy(
                category=category,
                retention_days=days,
                delete_method=method,
                note=note,
                updated_by="system",
            )
        )
        added += 1
    if added:
        db.commit()
    return added


def get_policy(db: Session, category: str) -> RetentionPolicy | None:
    return (
        db.query(RetentionPolicy)
        .filter(RetentionPolicy.category == category)
        .one_or_none()
    )


def last_purge_for(db: Session, category: str) -> PurgeRun | None:
    return (
        db.query(PurgeRun)
        .filter(PurgeRun.category == category)
        .order_by(PurgeRun.started_at.desc())
        .first()
    )


def upsert_policy(
    db: Session,
    *,
    category: str,
    operator: str,
    retention_days=UNSET,
    delete_method=UNSET,
    note=UNSET,
    legal_hold=UNSET,
    hold_case=UNSET,
) -> RetentionPolicy:
    """建立或修改保留政策（依 category upsert）；每次修改寫入 audit_logs。"""
    category = (category or "").strip()
    if not category:
        raise ValueError("category 不得為空")
    policy = get_policy(db, category)
    created = policy is None
    if created:
        policy = RetentionPolicy(category=category, updated_by=operator)
        db.add(policy)

    changes: dict = {}
    if retention_days is not UNSET:
        if retention_days is not None and (
            not isinstance(retention_days, int) or retention_days <= 0
        ):
            raise ValueError("retention_days 須為正整數或 null（null＝不自動刪除）")
        changes["retention_days"] = {"from": policy.retention_days, "to": retention_days}
        policy.retention_days = retention_days
    if delete_method is not UNSET:
        if delete_method not in DELETE_METHODS:
            raise ValueError(f"delete_method 須為 {sorted(DELETE_METHODS)} 之一")
        changes["delete_method"] = {"from": policy.delete_method, "to": delete_method}
        policy.delete_method = delete_method
    if note is not UNSET:
        changes["note"] = {"from": policy.note, "to": note}
        policy.note = note
    if legal_hold is not UNSET:
        changes["legal_hold"] = {"from": policy.legal_hold, "to": bool(legal_hold)}
        policy.legal_hold = bool(legal_hold)
    if hold_case is not UNSET:
        changes["hold_case"] = {"from": policy.hold_case, "to": hold_case}
        policy.hold_case = hold_case

    if created:
        if delete_method is UNSET or policy.delete_method is None:
            policy.delete_method = "manual"
            changes.setdefault("delete_method", {"from": None, "to": "manual"})

    policy.updated_by = operator
    db.add(
        AuditLog(
            tenant_id=None,
            actor=operator,
            action="retention.policy_updated",
            target=policy.category,
            detail={
                "created": created,
                "changes": changes or {"note": "no field changes"},
            },
        )
    )
    db.commit()
    db.refresh(policy)
    return policy


# ---------- purge ----------

def purge(
    db: Session,
    *,
    category: str = "audit_logs",
    dry_run: bool = True,
    operator: str = "system",
) -> dict:
    """手動觸發一次性 purge（預設 dry-run，只回筆數與範圍，不實際刪除）。

    只有 ``delete_method=purge_job`` 的類別（目前僅 audit_logs）可由 API purge；
    其他類別由基礎設施端（compactor／lifecycle）執行。
    """
    ensure_default_policies(db)
    policy = get_policy(db, category)
    if policy is None:
        raise PurgeError(404, f"类别 {category} 不存在")
    if policy.delete_method != PURGEABLE_METHOD:
        raise PurgeError(
            400,
            f"类别 {category} 的删除方式为 {policy.delete_method}（由基础设施端处理），"
            f"API 手动 purge 仅适用于 {PURGEABLE_METHOD}",
        )
    if policy.retention_days is None:
        raise PurgeError(400, f"类别 {category} 未设自动删除政策（retention_days=null），无法 purge")
    if policy.legal_hold:
        raise PurgeError(
            409, f"类别 {category} 处于 legal hold（案号：{policy.hold_case or '未登记'}），暂停自动删除"
        )

    platform_hold = (
        db.query(LegalHold)
        .filter(LegalHold.released_at.is_(None), LegalHold.scope_type == "platform")
        .one_or_none()
    )
    if platform_hold is not None:
        raise PurgeError(
            409, f"存在平台级 legal hold（案号：{platform_hold.case_number}），暂停 purge"
        )

    held_rows = (
        db.query(LegalHold.tenant_id)
        .filter(
            LegalHold.released_at.is_(None),
            LegalHold.scope_type == "tenant",
            LegalHold.tenant_id.isnot(None),
        )
        .all()
    )
    held_ids = [row[0] for row in held_rows]

    cutoff = _utcnow() - timedelta(days=policy.retention_days)
    query = db.query(AuditLog).filter(AuditLog.created_at < cutoff)
    if held_ids:
        # 平台條目（tenant_id 為 NULL）不在租戶 hold 範圍內，仍可在 purge 之列
        query = query.filter(
            or_(AuditLog.tenant_id.is_(None), AuditLog.tenant_id.notin_(held_ids))
        )
    targets = query.all()
    count = len(targets)

    started = _utcnow()
    if not dry_run and count:
        ids = [row.id for row in targets]
        for i in range(0, len(ids), 1000):
            (
                db.query(AuditLog)
                .filter(AuditLog.id.in_(ids[i : i + 1000]))
                .delete(synchronize_session=False)
            )

    run = PurgeRun(
        category=category,
        dry_run=dry_run,
        started_at=started,
        finished_at=_utcnow(),
        deleted_rows=count,
        detail={
            "cutoff": cutoff.isoformat(),
            "held_tenants_excluded": held_ids,
            "policy_retention_days": policy.retention_days,
        },
    )
    db.add(run)
    db.add(
        AuditLog(
            tenant_id=None,
            actor=operator,
            action="retention.purge",
            target=category,
            detail={
                "dry_run": dry_run,
                "deleted_rows": count,
                "cutoff": cutoff.isoformat(),
                "held_tenants_excluded": len(held_ids),
            },
        )
    )
    db.commit()
    db.refresh(run)
    return {
        "category": category,
        "dry_run": dry_run,
        "deleted_rows": count,
        "cutoff": cutoff.isoformat(),
        "held_tenants_excluded": len(held_ids),
        "policy_retention_days": policy.retention_days,
        "purge_run_id": run.id,
    }


# ---------- 稽核匯出／租戶自查 ----------

def _audit_row(log: AuditLog) -> dict:
    return {
        "id": log.id,
        "tenant_id": log.tenant_id,
        "actor": log.actor,
        "action": log.action,
        "target": log.target,
        "detail": log.detail or {},
        "created_at": log.created_at.isoformat() if log.created_at else None,
    }


def export_audit_logs(
    db: Session,
    *,
    tenant_id: str | None = None,
    action: str | None = None,
    actor: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    limit: int = 1000,
) -> list[dict]:
    """依條件匯出稽核日誌（供法律程序與外部稽核；§3.6.1）。"""
    query = db.query(AuditLog)
    if tenant_id:
        query = query.filter(AuditLog.tenant_id == tenant_id)
    if action:
        query = query.filter(AuditLog.action == action)
    if actor:
        query = query.filter(AuditLog.actor == actor)
    if since is not None:
        query = query.filter(AuditLog.created_at >= since)
    if until is not None:
        query = query.filter(AuditLog.created_at < until)
    rows = query.order_by(AuditLog.created_at.desc()).limit(max(1, min(limit, 10000))).all()
    return [_audit_row(row) for row in rows]


def tenant_audit_logs(db: Session, tenant_id: str, limit: int = 100) -> list[dict]:
    """租戶自身範圍之稽核紀錄（不含平台內部條目；§3.6.1）。"""
    return export_audit_logs(db, tenant_id=tenant_id, limit=limit)


# ---------- legal hold ----------

def list_legal_holds(db: Session, include_released: bool = True) -> list[LegalHold]:
    query = db.query(LegalHold)
    if not include_released:
        query = query.filter(LegalHold.released_at.is_(None))
    return query.order_by(LegalHold.created_at.desc()).all()


def add_legal_hold(
    db: Session,
    *,
    case_number: str,
    operator: str,
    scope_type: str = "tenant",
    tenant_id: str | None = None,
    note: str | None = None,
) -> LegalHold:
    """設定 legal hold（§5）：暫停自動刪除；僅營運者得設定與解除。"""
    case_number = (case_number or "").strip()
    if not case_number:
        raise ValueError("case_number 不得为空")
    if scope_type not in ("tenant", "platform"):
        raise ValueError("scope_type 须为 tenant 或 platform")
    if scope_type == "tenant":
        if not tenant_id:
            raise ValueError("tenant 范围须提供 tenant_id")
        tenant = db.query(Tenant).filter(Tenant.id == tenant_id).one_or_none()
        if tenant is None:
            raise ValueError("租户不存在")
    else:
        tenant_id = None

    dup_query = db.query(LegalHold).filter(
        LegalHold.case_number == case_number,
        LegalHold.released_at.is_(None),
    )
    if tenant_id is None:
        dup_query = dup_query.filter(LegalHold.tenant_id.is_(None))
    else:
        dup_query = dup_query.filter(LegalHold.tenant_id == tenant_id)
    if dup_query.first() is not None:
        raise ValueError(f"案号 {case_number} 已有生效中的 hold")

    hold = LegalHold(
        case_number=case_number,
        scope_type=scope_type,
        tenant_id=tenant_id,
        note=note,
        created_by=operator,
    )
    db.add(hold)
    db.add(
        AuditLog(
            tenant_id=None,
            actor=operator,
            action="retention.legal_hold_set",
            target=case_number,
            detail={"scope_type": scope_type, "tenant_id": tenant_id, "note": note},
        )
    )
    db.commit()
    db.refresh(hold)
    return hold


def release_legal_hold(db: Session, hold_id: str, operator: str) -> LegalHold:
    """解除 legal hold；解除後，超過保留期之資料於下次 purge 刪除（§5.3）。"""
    hold = db.query(LegalHold).filter(LegalHold.id == hold_id).one_or_none()
    if hold is None:
        raise ValueError("legal hold 不存在")
    if hold.released_at is not None:
        raise ValueError("此 hold 已解除")
    hold.released_at = _utcnow()
    db.add(
        AuditLog(
            tenant_id=None,
            actor=operator,
            action="retention.legal_hold_released",
            target=hold.case_number,
            detail={"hold_id": hold.id, "scope_type": hold.scope_type},
        )
    )
    db.commit()
    db.refresh(hold)
    return hold