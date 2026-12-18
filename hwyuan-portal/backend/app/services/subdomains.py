"""Username and subdomain validation / allocation (tasks 1.33, 1.39).

Rules come from architecture.md <介面定義 1> (v0.11):
- username: [a-z0-9]{3,20}, must NOT contain '-'
- subdomain label: <app>-<username>; app part is [a-z0-9-], no leading/
  trailing '-', no '--'; whole label <= 63 chars
- reserved labels refused (www, api, console, admin, mail, ...)
- uniqueness enforced by DB unique index; on conflict an automatic
  numeric suffix is appended
- after app deletion the subdomain enters a recovery period before it
  can be reused. WORKPKG-QS1（2026-12-18）：default 即刻釋放
  （SUBDOMAIN_RELEASE_DAYS=0 → recoverable_at = now）；回收期長度仍可
  經 env 配置，released_at／recoverable_at 保留供審計。
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.models import App, Subdomain, SubdomainStatus, Tenant

USERNAME_RE = re.compile(r"^[a-z0-9]{3,20}$")
APP_NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")

# Reserved labels (the app part of <app>-<user> that would collide with
# platform infrastructure). The plan lists "www、api、console、admin、mail 等".
RESERVED_LABELS = frozenset(
    {
        "www",
        "api",
        "console",
        "admin",
        "mail",
        "smtp",
        "ftp",
        "ssh",
        "ns1",
        "ns2",
        "dns",
        "status",
        "metrics",
        "grafana",
        "argocd",
        "health",
        "login",
        "sso",
        "billing",
        "docs",
        "cdn",
        "static",
        "assets",
        "tcp",
        "node",
    }
)


@dataclass
class ValidationResult:
    ok: bool
    reason: str | None = None


def validate_username(username: str) -> ValidationResult:
    """1.33: username must match [a-z0-9]{3,20} and not contain '-'."""
    if not username:
        return ValidationResult(False, "用戶名稱不得為空")
    if "-" in username:
        return ValidationResult(False, "用戶名稱不得含 '-'")
    if not USERNAME_RE.match(username):
        return ValidationResult(
            False, "用戶名稱須為 3–20 個小寫字母或數字（[a-z0-9]）"
        )
    return ValidationResult(True)


def validate_app_name(name: str) -> ValidationResult:
    """App part of the subdomain label: [a-z0-9-], no leading/trailing '-',
    no '--'."""
    if not name:
        return ValidationResult(False, "應用名稱不得為空")
    if name.startswith("-") or name.endswith("-"):
        return ValidationResult(False, "應用名稱不得以 '-' 開頭或結尾")
    if "--" in name:
        return ValidationResult(False, "應用名稱不得含 '--'")
    if not APP_NAME_RE.match(name):
        return ValidationResult(
            False, "應用名稱須為小寫字母、數字與 '-'（[a-z0-9-]）"
        )
    return ValidationResult(True)


def build_subdomain_label(app_name: str, username: str) -> ValidationResult:
    """Compose <app>-<user> and validate the whole label."""
    for vr in (validate_app_name(app_name), validate_username(username)):
        if not vr.ok:
            return vr
    label = f"{app_name}-{username}"
    if len(label) > settings.max_label_length:
        return ValidationResult(
            False, f"子網域標籤不得超過 {settings.max_label_length} 字元"
        )
    app_part = app_name.lower()
    if app_part in RESERVED_LABELS:
        return ValidationResult(False, f"'{app_name}' 為保留字，不可使用")
    return ValidationResult(True)


def _as_naive_utc(dt: datetime) -> datetime:
    """統一正規化為 naive UTC 再比較。

    SQLite 回傳的 datetime 無時區（naive），而 ``datetime.now(timezone.utc)``
    带時區（aware）；兩者直接比較會拋
    ``TypeError: can't compare offset-naive and offset-aware datetimes``。
    生产回归（2026-12-16）：DELETE app 後同名 POST 重用 label，
    ``recoverable_at``（naive，自 DB 載入）對 ``now``（aware）比較 → POST /v1/apps 500。
    """
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def _label_available(db: Session, label: str, ignore_app_id: str | None = None,
                     now: datetime | None = None) -> bool:
    now = _as_naive_utc(now or datetime.now(timezone.utc))
    row = db.query(Subdomain).filter(Subdomain.label == label).one_or_none()
    if row is None:
        return True
    if ignore_app_id is not None and row.app_id == ignore_app_id:
        return True
    # A label in recovery is NOT available until recoverable_at passes.
    if row.status == SubdomainStatus.IN_RECOVERY:
        if row.recoverable_at is not None and _as_naive_utc(row.recoverable_at) > now:
            return False
        # Recovery window elapsed -> reusable.
        return True
    return False


def allocate_subdomain(
    db: Session,
    tenant: Tenant,
    app: App,
) -> Subdomain:
    """1.39: allocate a unique subdomain; on conflict append a numeric
    suffix automatically. Raises ValueError when nothing fits."""
    label = build_subdomain_label(app.name, tenant.username)
    if not label.ok:
        raise ValueError(label.reason)

    base = f"{app.name}-{tenant.username}"
    candidate = base
    for attempt in range(100):
        if attempt > 0:
            candidate = f"{base}-{attempt + 1}"  # base-2, base-3, ...
        if _label_available(db, candidate):
            # WORKPKG-QS1：label「可用」但有舊 row（IN_RECOVERY 且回收期已過）
            # → 原地重用該 row。若插入新 row 會撞 label unique index →
            # IntegrityError → 永遠退回 suffix label，舊網址無法真正重用。
            # released_at／recoverable_at 保留舊值供審計（status 已回 ACTIVE）。
            existing = (
                db.query(Subdomain)
                .filter(Subdomain.label == candidate)
                .one_or_none()
            )
            if existing is not None:
                existing.tenant_id = tenant.id
                existing.app_id = app.id
                existing.fqdn = f"{candidate}.{settings.subdomain_base_domain}"
                existing.status = SubdomainStatus.ACTIVE
                db.flush()
                return existing
            sub = Subdomain(
                label=candidate,
                fqdn=f"{candidate}.{settings.subdomain_base_domain}",
                tenant_id=tenant.id,
                app_id=app.id,
                status=SubdomainStatus.ACTIVE,
            )
            db.add(sub)
            try:
                db.flush()
                return sub
            except IntegrityError:
                db.rollback()
                # Lost the race; retry with the next suffix.
    raise ValueError(f"無法為 '{base}' 分配唯一子網域（超過 100 次嘗試）")


def check_subdomain(db: Session, label: str) -> ValidationResult:
    """Validate + availability check for an arbitrary label."""
    if "-" not in label:
        return ValidationResult(False, "子網域標籤須為 <應用>-<用戶> 格式")
    app_part, _, user_part = label.rpartition("-")
    vr = build_subdomain_label(app_part, user_part)
    if not vr.ok:
        return vr
    if not _label_available(db, label):
        return ValidationResult(False, "子網域已被使用或仍在回收期內")
    return ValidationResult(True)


def release_subdomain(db: Session, sub: Subdomain) -> Subdomain:
    """Move a subdomain into the recovery period.

    WORKPKG-QS1：``settings.subdomain_release_days`` default 0 →
    ``recoverable_at = now``，刪 app 後網址即刻可重用；回收期長度仍可由
    env 配置（>0 時恢復既有視窗行為）。``released_at``／``recoverable_at``
    保留供審計。
    """
    now = datetime.now(timezone.utc)
    sub.status = SubdomainStatus.IN_RECOVERY
    sub.released_at = now
    sub.recoverable_at = now + timedelta(days=settings.subdomain_release_days)
    db.flush()
    return sub


def is_reusable(sub: Subdomain, now: datetime | None = None) -> bool:
    """True when the recovery window has elapsed (or the label was never released)."""
    now = _as_naive_utc(now or datetime.now(timezone.utc))
    if sub.status == SubdomainStatus.ACTIVE:
        return False  # still in use by an app
    if sub.recoverable_at is None:
        return True
    return _as_naive_utc(sub.recoverable_at) <= now
