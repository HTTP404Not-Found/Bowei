"""job_runs（task 1.43／工作包 MJ）：应用 job 执行记录。

``POST /v1/apps/{id}:run-job`` 每次派送一筆 JobRun（queued -> running ->
succeeded | failed）。Portal 只記錄意圖與狀態；實際執行由 operator 端接手。
鏈：bdc3ee42025f -> a1c0e5f9d2b4 -> d4e5f6a1540b -> f5e6d7c8b9a0 -> 本遷移。
注意：本遷移未在實際 PostgreSQL 上執行過（測試環境用 Base.metadata.create_all）【不確定】。
status 以 String 儲存（模型層 Enum(native_enum=False)），與其余列一致。
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a7c9e1b3d5f2"
down_revision: Union[str, None] = "f5e6d7c8b9a0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "job_runs",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("tenant_id", sa.String(length=32), nullable=False),
        sa.Column("app_id", sa.String(length=32), nullable=False),
        sa.Column(
            "status", sa.String(length=16), nullable=False, server_default="queued"
        ),
        sa.Column("detail", sa.JSON(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
        sa.ForeignKeyConstraint(["app_id"], ["apps.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_job_runs_tenant_id"), "job_runs", ["tenant_id"], unique=False
    )
    op.create_index(op.f("ix_job_runs_app_id"), "job_runs", ["app_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_job_runs_app_id"), table_name="job_runs")
    op.drop_index(op.f("ix_job_runs_tenant_id"), table_name="job_runs")
    op.drop_table("job_runs")