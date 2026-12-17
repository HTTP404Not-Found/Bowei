"""nodes requests columns (WORKPKG-W3 / UA10-B1).

Node 新增「pod requests 加總」欄位（cpu_requested_millicores、
memory_requested_mb），由 cluster 同步（app/services/node_sync.py）聚合
各 pod ``resources.requests`` 寫入；server_default="0" 向後相容
（舊列＝0＝無資料，NodeOut 同步加 optional 欄、預設 0）。

鏈：bdc3ee42025f -> a1c0e5f9d2b4 -> d4e5f6a1540b -> f5e6d7c8b9a0 ->
a7c9e1b3d5f2 -> e9a1c3d5b7f2 -> c9e1a3b5d7f4 -> 本遷移。
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "b7d2e9f4a1c6"
down_revision: Union[str, None] = "c9e1a3b5d7f4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "nodes",
        sa.Column(
            "cpu_requested_millicores",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "nodes",
        sa.Column("memory_requested_mb", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_column("nodes", "memory_requested_mb")
    op.drop_column("nodes", "cpu_requested_millicores")