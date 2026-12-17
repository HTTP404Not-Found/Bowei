"""2.23 保留管理：retention_policies、purge_runs、legal_holds + audit_logs.created_at 索引。

工作包 IN。對齊 docs/ops/retention-policy.md §3.6.2 之資料模型設計。
鏈：bdc3ee42025f -> a1c0e5f9d2b4 -> d4e5f6a1540b -> 本遷移。
注意：本遷移未在實際 PostgreSQL 上執行過（測試環境用 Base.metadata.create_all）【不確定】。
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "f5e6d7c8b9a0"
down_revision: Union[str, None] = "d4e5f6a1540b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "retention_policies",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("retention_days", sa.Integer(), nullable=True),
        sa.Column("delete_method", sa.String(length=32), nullable=False),
        sa.Column("legal_hold", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("hold_case", sa.String(length=128), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("updated_by", sa.String(length=128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("category", name="uq_retention_policies_category"),
    )
    op.create_index(
        op.f("ix_retention_policies_category"),
        "retention_policies",
        ["category"],
        unique=False,
    )
    op.create_table(
        "purge_runs",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("dry_run", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_rows", sa.Integer(), nullable=True),
        sa.Column("detail", sa.JSON(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_purge_runs_category"),
        "purge_runs",
        ["category"],
        unique=False,
    )
    op.create_table(
        "legal_holds",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("case_number", sa.String(length=128), nullable=False),
        sa.Column("scope_type", sa.String(length=16), nullable=False, server_default="tenant"),
        sa.Column("tenant_id", sa.String(length=32), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(length=128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_legal_holds_case_number"),
        "legal_holds",
        ["case_number"],
        unique=False,
    )
    # retention-policy.md §3.6.2：audit_logs.created_at 原無索引，批次刪除（purge）需要
    op.create_index(
        op.f("ix_audit_logs_created_at"),
        "audit_logs",
        ["created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_audit_logs_created_at"), table_name="audit_logs")
    op.drop_index(op.f("ix_legal_holds_case_number"), table_name="legal_holds")
    op.drop_table("legal_holds")
    op.drop_index(op.f("ix_purge_runs_category"), table_name="purge_runs")
    op.drop_table("purge_runs")
    op.drop_index(op.f("ix_retention_policies_category"), table_name="retention_policies")
    op.drop_table("retention_policies")