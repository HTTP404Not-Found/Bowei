"""工作包 NZ（1.49 處理紀錄收尾）：AbuseReport 結案欄位 migration。

`abuse_reports` 新增 `handled_by`／`resolved_at`（admin `:resolve` 端點寫入，
1.49 DoD「處理紀錄」）。純 DDL 加欄位，nullable、無回填。
鏈：bdc3ee42025f -> a1c0e5f9d2b4 -> d4e5f6a1540b -> f5e6d7c8b9a0
-> a7c9e1b3d5f2 -> e9a1c3d5b7f2（工作包 ML）-> 本遷移。
注意：本遷移未在實際 PostgreSQL 上執行過（測試環境用 SQLite／
Base.metadata.create_all）【不確定】。
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c9e1a3b5d7f4"
down_revision: Union[str, None] = "e9a1c3d5b7f2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "abuse_reports",
        sa.Column("handled_by", sa.String(length=253), nullable=True),
    )
    op.add_column(
        "abuse_reports",
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("abuse_reports", "resolved_at")
    op.drop_column("abuse_reports", "handled_by")