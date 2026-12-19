"""nodes.kvm：節點是否支援 KVM（只有這類節點能跑租戶容器）。

鏈：... -> b7d2e9f4a1c6 -> 本遷移。
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c3f5a7b9d1e2"
down_revision: Union[str, None] = "b7d2e9f4a1c6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("nodes", sa.Column("kvm", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("nodes", "kvm")
