"""Demo seed script (demo data seeding).

Creates a demo tenant (``demo``), two apps (``nginx`` x3 replicas,
``whoami`` x2 replicas) and a wallet with an initial balance.

Idempotent: safe to re-run — existing rows are reused, missing rows are
created, and nothing is ever duplicated.

Usage:
    python backend/scripts/seed_demo.py                 # uses DATABASE_URL (default sqlite:///./dev.db)
    python backend/scripts/seed_demo.py --db-url sqlite:///./seed.db
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

# Allow running as a plain script from anywhere in the repo.
_BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))

from app.db import Base  # noqa: E402
from app.models import (  # noqa: E402
    App,
    AppMode,
    AppOS,
    AppStatus,
    UsageRecord,
    Wallet,
)
from app.models import Tenant, TrustLevel  # noqa: E402

DEMO_USERNAME = "demo"
DEMO_WALLET_BALANCE_CENTS = 5000  # NT$50 demo balance
DEMO_WALLET_ALERT_CENTS = 1000
# 預設 demo cognito_sub（可用 --cognito-sub 覆蓋）；詳情頁／admin 流程需要
# tenant 带 cognito_sub 才能對應 Cognito 身分（WORKPKG-BZ8）。
DEMO_COGNITO_SUB = "demo-cognito-sub-seed"

# (name, image, replicas) — the apps the demo tenant owns.
DEMO_APPS = [
    ("nginx", "nginx:latest", 3),
    ("whoami", "traefik/whoami:latest", 2),
]


# run_options 必备 ``volumes: []``——詳情頁（frontend apps/[id]）直接讀
# ``run_options.volumes.length``，缺 key 会抛错（WORKPKG-BZ8）。
DEMO_RUN_OPTIONS = {"replicas": None, "ports": [80], "volumes": []}


def _run_options(replicas: int) -> dict:
    return {**DEMO_RUN_OPTIONS, "replicas": replicas}


def seed(db: Session, cognito_sub: str | None = DEMO_COGNITO_SUB) -> dict:
    """Seed (or top-up) the demo tenant in an existing session.

    Returns a small summary dict: {"created": bool, "apps": n, ...}.
    Idempotent — re-running updates nothing that is already correct and
    creates nothing twice.
    """
    created_tenant = False
    tenant = (
        db.query(Tenant)
        .filter(Tenant.username == DEMO_USERNAME)
        .one_or_none()
    )
    if tenant is None:
        tenant = Tenant(
            username=DEMO_USERNAME,
            namespace=f"t-{DEMO_USERNAME}",
            trust_level=TrustLevel.STANDARD,
            cognito_sub=cognito_sub,
            quota_apps=5,
            quota_cpu=2000,
            quota_memory_mb=2048,
        )
        db.add(tenant)
        db.flush()  # assign tenant.id
        created_tenant = True
    elif cognito_sub is not None and tenant.cognito_sub is None:
        # 旧版 seed 建的 demo tenant 没有 cognito_sub → 補齊（冪等）。
        tenant.cognito_sub = cognito_sub

    # Wallet: create only when missing; never reset an existing balance.
    wallet = (
        db.query(Wallet)
        .filter(Wallet.tenant_id == tenant.id)
        .one_or_none()
    )
    created_wallet = False
    if wallet is None:
        wallet = Wallet(
            tenant_id=tenant.id,
            balance_cents=DEMO_WALLET_BALANCE_CENTS,
            low_balance_alert_cents=DEMO_WALLET_ALERT_CENTS,
        )
        db.add(wallet)
        created_wallet = True

    # Apps: match by (tenant, name) among live rows; create or keep-as-is.
    apps_created = 0
    apps_updated = 0
    for name, image, replicas in DEMO_APPS:
        app = (
            db.query(App)
            .filter(
                App.tenant_id == tenant.id,
                App.name == name,
                App.deleted_at.is_(None),
            )
            .one_or_none()
        )
        if app is None:
            app = App(
                tenant_id=tenant.id,
                name=name,
                image=image,
                os=AppOS.LINUX,
                mode=AppMode.SERVICE,
                status=AppStatus.RUNNING,
                replicas=replicas,
                cpu_millicores=250,
                memory_mb=256,
                run_options=_run_options(replicas),
            )
            db.add(app)
            apps_created += 1
        elif (app.replicas, app.status) != (replicas, AppStatus.RUNNING):
            # Re-run converges drifted demo rows back to the demo shape.
            app.replicas = replicas
            app.status = AppStatus.RUNNING
            app.deleted_at = None
            app.run_options = _run_options(replicas)
            apps_updated += 1
        elif "volumes" not in (app.run_options or {}):
            # WORKPKG-BZ8：旧 seed 列缺 volumes key → 詳情頁會崩，補齊。
            # （注意用 key 存在性判斷，不能用 truthiness——空 list 也是合法值）
            app.run_options = _run_options(app.replicas)
            apps_updated += 1

    # One demo usage record for the current month (billing sample data).
    now = datetime.now(timezone.utc)
    period_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    period_end = now
    existing_usage = (
        db.query(UsageRecord)
        .filter(
            UsageRecord.tenant_id == tenant.id,
            UsageRecord.period_start == period_start,
        )
        .one_or_none()
    )
    created_usage = False
    if existing_usage is None:
        db.add(
            UsageRecord(
                tenant_id=tenant.id,
                period_start=period_start,
                period_end=period_end,
                cpu_core_hours=1.5,
                memory_gb_hours=0.75,
                storage_gb_hours=0.0,
                network_gb=0.1,
                cost_cents=120,
            )
        )
        created_usage = True

    db.commit()
    return {
        "tenant": DEMO_USERNAME,
        "tenant_id": tenant.id,
        "tenant_created": created_tenant,
        "wallet_created": created_wallet,
        "wallet_balance_cents": wallet.balance_cents,
        "apps_created": apps_created,
        "apps_updated": apps_updated,
        "usage_created": created_usage,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Seed the demo tenant/apps/wallet.")
    parser.add_argument(
        "--db-url",
        default=None,
        help="SQLAlchemy database URL (default: $DATABASE_URL or sqlite:///./dev.db)",
    )
    parser.add_argument(
        "--cognito-sub",
        default=DEMO_COGNITO_SUB,
        help="demo tenant 的 Cognito sub（預設 demo-cognito-sub-seed；空字串＝不設）",
    )
    args = parser.parse_args(argv)

    import os

    cognito_sub = (args.cognito_sub or "").strip() or None
    db_url = args.db_url or os.environ.get("DATABASE_URL") or "sqlite:///./dev.db"
    connect_args = {"check_same_thread": False} if db_url.startswith("sqlite") else {}
    engine = create_engine(db_url, connect_args=connect_args, future=True)
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with SessionLocal() as session:
        summary = seed(session, cognito_sub=cognito_sub)
    engine.dispose()
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())