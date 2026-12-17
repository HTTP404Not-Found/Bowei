"""Shared fixtures: in-memory SQLite + TestClient."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import Base, get_db
from app.main import app as fastapi_app
from app.models import Tenant
from app.services.tenants import create_tenant


@pytest.fixture(autouse=True)
def _raise_rate_limit(monkeypatch):
    """限流 middleware 的計數跨測試累積（程序內 sliding window，
    per-IP 120/min）；測試請求量大時會誤觸 429。沿用
    tests/test_workpkg_l.py 的模式：以 dataclasses.replace 替換
    app.middleware 模块里的 settings 参照，monkeypatch 結束自動還原。"""
    import dataclasses

    from app import middleware as mw
    from app.config import settings

    big = dataclasses.replace(
        settings,
        rate_limit_per_ip_per_minute=1000000,
        rate_limit_per_tenant_per_minute=1000000,
    )
    monkeypatch.setattr(mw, "settings", big)


@pytest.fixture()
def db_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    session = TestingSession()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture()
def client(db_session):
    def _override_get_db():
        try:
            yield db_session
        finally:
            pass

    fastapi_app.dependency_overrides[get_db] = _override_get_db
    with TestClient(fastapi_app) as c:
        yield c
    fastapi_app.dependency_overrides.clear()


@pytest.fixture()
def tenant(db_session) -> Tenant:
    return create_tenant(db_session, "alice", cognito_sub="test-sub-alice")
