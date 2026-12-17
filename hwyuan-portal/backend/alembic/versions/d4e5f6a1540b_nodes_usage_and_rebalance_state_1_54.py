"""nodes usage columns + rebalance_states (task 1.54).

工作包 CO：Node 新增「要求與實際用量、Pod 分佈」欄位，并新增
rebalance_states 表（門檻、暫停／恢復）。鏈：bdc3ee42025f ->
a1c0e5f9d2b4 -> 本遷移。注意：本遷移未在實際 PostgreSQL 上執行過
（測試環境用 Base.metadata.create_all）【不確定】。
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "d4e5f6a1540b"
down_revision: Union[str, None] = "a1c0e5f9d2b4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "nodes",
        sa.Column(
            "cpu_used_millicores",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "nodes",
        sa.Column("memory_used_mb", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "nodes",
        sa.Column("pod_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_table(
        "rebalance_states",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("scope", sa.String(length=128), nullable=False),
        sa.Column("paused", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("threshold_percent", sa.Integer(), nullable=True),
        sa.Column("updated_by", sa.String(length=128), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("scope", name="uq_rebalance_states_scope"),
    )
    op.create_index(
        op.f("ix_rebalance_states_scope"),
        "rebalance_states",
        ["scope"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_rebalance_states_scope"), table_name="rebalance_states")
    op.drop_table("rebalance_states")
    op.drop_column("nodes", "pod_count")
    op.drop_column("nodes", "memory_used_mb")
    op.drop_column("nodes", "cpu_used_millicores")