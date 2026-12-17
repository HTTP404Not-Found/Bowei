"""工作包 ML：HPA target_utilization 後端 schema＋PATCH merge＋migration 回填。

對應 docs/WORKPKG-ML.md：
1. schemas.AppAutoscaling 新增 target_utilization（1–100）與預設值常數。
2. PATCH /v1/apps/{id} autoscaling 採 merge 語義：未送出的欄位不覆蓋既有值；
   enabled=True 且無 target_utilization 時補預設 70。
3. alembic e9a1c3d5b7f2 的 backfill(bind) 對既有 run_options JSON 回填。
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import Base
from app.schemas import DEFAULT_TARGET_UTILIZATION, AppAutoscaling

HDRS = {"X-Test-Sub": "test-sub-alice"}

MIGRATION_PATH = (
    Path(__file__).resolve().parents[1]
    / "alembic"
    / "versions"
    / "e9a1c3d5b7f2_apps_autoscaling_target_utilization_ml.py"
)


def _load_migration():
    spec = importlib.util.spec_from_file_location("ml_migration", MIGRATION_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _create_app(client, name="web", image="nginx:latest"):
    resp = client.post(
        "/v1/apps",
        json={"name": name, "image": image, "replicas": 1,
              "cpu_millicores": 250, "memory_mb": 256},
        headers=HDRS,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


# ---------------------------------------------------------------------------
# 1. Schema：欄位定義與邊界
# ---------------------------------------------------------------------------


def test_schema_target_utilization_defaults_and_bounds():
    auto = AppAutoscaling(enabled=True, min_replicas=1, max_replicas=3)
    assert auto.target_utilization is None
    assert DEFAULT_TARGET_UTILIZATION == 70


@pytest.mark.parametrize("bad", [0, 101, -5])
def test_schema_target_utilization_rejects_out_of_range(bad):
    with pytest.raises(ValueError):
        AppAutoscaling(enabled=True, target_utilization=bad)


def test_schema_target_utilization_accepts_valid_range():
    auto = AppAutoscaling(enabled=True, target_utilization=1)
    assert auto.target_utilization == 1
    auto = AppAutoscaling(enabled=True, target_utilization=100)
    assert auto.target_utilization == 100


# ---------------------------------------------------------------------------
# 2. PATCH /v1/apps/{id}：target_utilization 持久化＋merge 語義
# ---------------------------------------------------------------------------


def test_patch_autoscaling_persists_target_utilization(client, tenant):
    app = _create_app(client)
    resp = client.patch(
        f"/v1/apps/{app['id']}",
        json={"autoscaling": {"enabled": True, "min_replicas": 1,
                              "max_replicas": 5, "target_utilization": 85}},
        headers=HDRS,
    )
    assert resp.status_code == 200, resp.text
    auto = resp.json()["run_options"]["autoscaling"]
    assert auto["enabled"] is True
    assert auto["target_utilization"] == 85
    assert auto["min_replicas"] == 1
    assert auto["max_replicas"] == 5


def test_patch_autoscaling_enabled_without_target_gets_default(client, tenant):
    app = _create_app(client)
    resp = client.patch(
        f"/v1/apps/{app['id']}",
        json={"autoscaling": {"enabled": True, "min_replicas": 2,
                              "max_replicas": 4}},
        headers=HDRS,
    )
    assert resp.status_code == 200, resp.text
    auto = resp.json()["run_options"]["autoscaling"]
    assert auto["target_utilization"] == DEFAULT_TARGET_UTILIZATION


def test_patch_autoscaling_merge_preserves_existing_target(client, tenant):
    """前端 AutoScalingPanel 未帶 target_utilization 的 PATCH 不得洗掉既有值。"""
    app = _create_app(client)
    first = client.patch(
        f"/v1/apps/{app['id']}",
        json={"autoscaling": {"enabled": True, "min_replicas": 1,
                              "max_replicas": 5, "target_utilization": 90}},
        headers=HDRS,
    )
    assert first.status_code == 200, first.text
    second = client.patch(
        f"/v1/apps/{app['id']}",
        json={"autoscaling": {"enabled": True, "min_replicas": 2,
                              "max_replicas": 6}},
        headers=HDRS,
    )
    assert second.status_code == 200, second.text
    auto = second.json()["run_options"]["autoscaling"]
    assert auto["target_utilization"] == 90  # 保留
    assert auto["min_replicas"] == 2          # 更新
    assert auto["max_replicas"] == 6          # 更新


def test_patch_autoscaling_invalid_target_rejected(client, tenant):
    app = _create_app(client)
    resp = client.patch(
        f"/v1/apps/{app['id']}",
        json={"autoscaling": {"enabled": True, "target_utilization": 0}},
        headers=HDRS,
    )
    assert resp.status_code == 422


def test_patch_autoscaling_disabled_no_default_target(client, tenant):
    """enabled=False 時不補預設值（HPA 關閉無目標利用率語義）。"""
    app = _create_app(client)
    resp = client.patch(
        f"/v1/apps/{app['id']}",
        json={"autoscaling": {"enabled": False}},
        headers=HDRS,
    )
    assert resp.status_code == 200, resp.text
    auto = resp.json()["run_options"]["autoscaling"]
    assert auto["enabled"] is False
    assert auto.get("target_utilization") is None


def test_get_app_returns_target_utilization(client, tenant):
    app = _create_app(client)
    client.patch(
        f"/v1/apps/{app['id']}",
        json={"autoscaling": {"enabled": True, "target_utilization": 60}},
        headers=HDRS,
    )
    resp = client.get(f"/v1/apps/{app['id']}", headers=HDRS)
    assert resp.status_code == 200, resp.text
    assert resp.json()["run_options"]["autoscaling"]["target_utilization"] == 60


# ---------------------------------------------------------------------------
# 3. Migration：backfill 回填既有 run_options JSON
# ---------------------------------------------------------------------------


@pytest.fixture()
def migration_db():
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


def _seed_app(session, app_id, run_options):
    from app.models import App, AppOS, AppMode, AppStatus

    session.add(
        App(
            id=app_id,
            tenant_id="t-ml",
            name=f"app-{app_id}",
            image="nginx:latest",
            os=AppOS.LINUX,
            mode=AppMode.SERVICE,
            status=AppStatus.RUNNING,
            run_options=run_options,
            replicas=1,
            cpu_millicores=250,
            memory_mb=256,
        )
    )
    session.commit()


def test_migration_backfill_fills_enabled_missing_target(migration_db):
    module = _load_migration()
    _seed_app(
        migration_db,
        "app-1",
        {"autoscaling": {"enabled": True, "min_replicas": 1, "max_replicas": 3}},
    )
    _seed_app(
        migration_db,
        "app-2",
        {"ports": [], "env": {}},  # 無 autoscaling：不處理
    )
    updated = module.backfill(migration_db.connection())
    assert updated == 1
    from app.models import App

    row = migration_db.query(App).filter(App.id == "app-1").one()
    assert row.run_options["autoscaling"]["target_utilization"] == 70
    row2 = migration_db.query(App).filter(App.id == "app-2").one()
    assert "autoscaling" not in row2.run_options


def test_migration_backfill_skips_existing_and_disabled(migration_db):
    module = _load_migration()
    _seed_app(
        migration_db,
        "app-3",
        {"autoscaling": {"enabled": True, "target_utilization": 88}},
    )
    _seed_app(
        migration_db,
        "app-4",
        {"autoscaling": {"enabled": False}},
    )
    updated = module.backfill(migration_db.connection())
    assert updated == 0
    from app.models import App

    row3 = migration_db.query(App).filter(App.id == "app-3").one()
    assert row3.run_options["autoscaling"]["target_utilization"] == 88  # 不被覆蓋
    row4 = migration_db.query(App).filter(App.id == "app-4").one()
    assert "target_utilization" not in row4.run_options["autoscaling"]


def test_migration_chain_head(migration_db):
    """新遷移接在 a7c9e1b3d5f2（工作包 MJ）之上，維持單一 head。"""
    module = _load_migration()
    assert module.revision == "e9a1c3d5b7f2"
    assert module.down_revision == "a7c9e1b3d5f2"