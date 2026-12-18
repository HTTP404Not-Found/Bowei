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


@pytest.fixture(autouse=True)
def _allow_test_sub(monkeypatch):
    """WORKPKG-BZ2（P1）：X-Test-Sub 改为預設拒絕——需 ALLOW_TEST_SUB=1
    且非 production。測試套件以 X-Test-Sub 標頭模擬租戶身分，故在此
    autouse 开启開關（等价於本机測試環境显式声明允许）；需要验证拒絕
    行为的测试（tests/test_workpkg_bz2.py）自行 monkeypatch.delenv。"""
    monkeypatch.setenv("ALLOW_TEST_SUB", "1")


@pytest.fixture(autouse=True)
def _no_stack_deploy_worker(monkeypatch):
    """WORKPKG-BZ7：``POST /v1/stacks``／``:deploy`` 會背景執行部署（生產
    行為）；測試預設把 enqueue 设为 no-op，保持斷言確定性（202＋任務記錄
    仍寫入 DB）。部署邏輯本身由 tests/test_workpkg_bz7.py 直接呼叫
    ``stack_deploy.deploy_stack``／``run_deployment`` 覆蓋。"""
    from app.services import stack_deploy

    monkeypatch.setattr(stack_deploy, "enqueue_deployment", lambda deployment_id: None)


@pytest.fixture(autouse=True)
def _no_image_suggest_network(monkeypatch):
    """WORKPKG-CF1：短名映像建議會查 Docker Hub search（真網路）——測試
    預設關閉（APP_IMAGE_SUGGEST_ENABLED=0）維持套件零網路原則；需要驗證
    建議的測試自行 monkeypatch ``image_suggest._get_search_client`` 並把
    環境變數設回 1。"""
    monkeypatch.setenv("APP_IMAGE_SUGGEST_ENABLED", "0")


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
    t = create_tenant(db_session, "alice", cognito_sub="test-sub-alice")
    # 新用戶預設有 20 美金贈送額度；既有計費測試以 0 餘額為基準，這裡歸零。
    t.wallet.balance_cents = 0
    db_session.commit()
    return t
