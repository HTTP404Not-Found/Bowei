"""Tests for scripts/seed_demo.py."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

_BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))
if str(_BACKEND_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT / "scripts"))

from app.db import Base  # noqa: E402
from app.models import App, Tenant, Wallet  # noqa: E402
from seed_demo import DEMO_APPS, DEMO_USERNAME, DEMO_WALLET_BALANCE_CENTS, seed  # noqa: E402


@pytest.fixture()
def session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    s = Session()
    try:
        yield s
    finally:
        s.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_seed_creates_tenant_apps_wallet(session):
    summary = seed(session)
    assert summary["tenant_created"] is True

    tenant = session.query(Tenant).filter(Tenant.username == DEMO_USERNAME).one()
    assert tenant.namespace == "t-demo"

    apps = {
        a.name: a
        for a in session.query(App).filter(App.tenant_id == tenant.id).all()
    }
    assert set(apps) == {name for name, _, _ in DEMO_APPS}
    for name, image, replicas in DEMO_APPS:
        assert apps[name].image == image
        assert apps[name].replicas == replicas

    wallet = session.query(Wallet).filter(Wallet.tenant_id == tenant.id).one()
    assert wallet.balance_cents == DEMO_WALLET_BALANCE_CENTS


def test_seed_is_idempotent(session):
    first = seed(session)
    second = seed(session)

    assert first["tenant_created"] is True
    assert second["tenant_created"] is False
    assert second["apps_created"] == 0
    assert second["apps_updated"] == 0
    assert second["wallet_created"] is False

    tenants = session.query(Tenant).filter(Tenant.username == DEMO_USERNAME).count()
    assert tenants == 1
    apps = session.query(App).count()
    assert apps == len(DEMO_APPS)
    wallets = session.query(Wallet).count()
    assert wallets == 1


def test_seed_converges_drifted_app(session):
    seed(session)
    tenant = session.query(Tenant).filter(Tenant.username == DEMO_USERNAME).one()
    app = session.query(App).filter(App.tenant_id == tenant.id, App.name == "nginx").one()
    app.replicas = 1  # simulate drift

    seed(session)
    session.refresh(app)
    assert app.replicas == 3