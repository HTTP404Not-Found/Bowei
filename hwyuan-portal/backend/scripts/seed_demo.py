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

# (name, image, replicas) — the apps the demo tenant owns.
DEMO_APPS = [
    ("nginx", "nginx:latest", 3),
    ("whoami", "traefik/whoami:latest", 2),
]


def seed(db: Session) -> dict:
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
            quota_apps=5,
            quota_cpu=2000,
            quota_memory_mb=2048,
        )
        db.add(tenant)
        db.flush()  # assign tenant.id
        created_tenant = True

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
                run_options={"replicas": replicas, "ports": [80]},
            )
            db.add(app)
            apps_created += 1
        elif (app.replicas, app.status) != (replicas, AppStatus.RUNNING):
            # Re-run converges drifted demo rows back to the demo shape.
            app.replicas = replicas
            app.status = AppStatus.RUNNING
            app.deleted_at = None
            app.run_options = {"replicas": replicas, "ports": [80]}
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
    args = parser.parse_args(argv)

    import os

    db_url = args.db_url or os.environ.get("DATABASE_URL") or "sqlite:///./dev.db"
    connect_args = {"check_same_thread": False} if db_url.startswith("sqlite") else {}
    engine = create_engine(db_url, connect_args=connect_args, future=True)
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with SessionLocal() as session:
        summary = seed(session)
    engine.dispose()
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())