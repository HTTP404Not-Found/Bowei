"""工作包 ML：HPA target_utilization data migration.

`AppAutoscaling` schema 新增 `target_utilization`（CPU 目標利用率 %）後，
既有 `apps.run_options["autoscaling"]` 中 enabled 且無 target_utilization 的
記錄需要補預設值（schemas.DEFAULT_TARGET_UTILIZATION＝70），讓前端
AutoScalingPanel 的唯讀顯示與 PATCH merge 語義有一致的基線。

run_options 是 JSON 欄位，無需 DDL；本遷移為純資料回填。
回填邏輯抽成 `backfill(bind)` 純函式，便於單元測試直接呼叫。
鏈：bdc3ee42025f -> a1c0e5f9d2b4 -> d4e5f6a1540b -> f5e6d7c8b9a0
-> a7c9e1b3d5f2（工作包 MJ job_runs，同級並行工作包）-> 本遷移。
注意：本遷移未在實際 PostgreSQL 上執行過（測試環境用 SQLite／
Base.metadata.create_all）【不確定】；bind 層級寫法與 SQLAlchemy Core
相容，SQLite 與 PostgreSQL 均可執行。
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "e9a1c3d5b7f2"
down_revision: Union[str, None] = "a7c9e1b3d5f2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

DEFAULT_TARGET_UTILIZATION = 70


def backfill(bind) -> int:
    """對 apps.run_options JSON 回填 target_utilization 預設值。

    只處理 `run_options["autoscaling"]` 為 dict、enabled 為 truthy、
    且尚無 target_utilization（key 不存在或為 None）的記錄；回傳更新筆數。
    """
    apps = sa.table(
        "apps",
        sa.column("id", sa.String),
        sa.column("run_options", sa.JSON),
    )
    rows = bind.execute(
        sa.select(apps.c.id, apps.c.run_options)
    ).all()
    updated = 0
    for row in rows:
        run_options = row.run_options
        if not isinstance(run_options, dict):
            continue
        auto = run_options.get("autoscaling")
        if not isinstance(auto, dict) or not auto.get("enabled"):
            continue
        if auto.get("target_utilization") is not None:
            continue
        new_options = dict(run_options)
        new_auto = dict(auto)
        new_auto["target_utilization"] = DEFAULT_TARGET_UTILIZATION
        new_options["autoscaling"] = new_auto
        bind.execute(
            apps.update()
            .where(apps.c.id == row.id)
            .values(run_options=new_options)
        )
        updated += 1
    return updated


def upgrade() -> None:
    backfill(op.get_bind())


def downgrade() -> None:
    # 回填的預設值無法與使用者顯式設定 70 區分，downgrade 不移除欄位
    # （JSON 欄位本身無 DDL 可回滾）；僅記錄於此。
    pass