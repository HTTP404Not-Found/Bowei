"""catalog cache entries (task 1.34: Docker Hub 搜尋結果快取於 PostgreSQL)

Revision ID: a1c0e5f9d2b4
Revises: bdc3ee42025f
Create Date: 2026-12-16

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'a1c0e5f9d2b4'
down_revision: Union[str, None] = 'bdc3ee42025f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'catalog_cache_entries',
        sa.Column('id', sa.String(length=32), nullable=False),
        sa.Column('cache_key', sa.String(length=253), nullable=False),
        sa.Column('query', sa.String(length=200), nullable=False),
        sa.Column('result_limit', sa.Integer(), nullable=False),
        sa.Column('results', sa.JSON(), nullable=True),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('cache_key'),
    )
    op.create_index(
        op.f('ix_catalog_cache_entries_cache_key'),
        'catalog_cache_entries', ['cache_key'], unique=False,
    )
    op.create_index(
        op.f('ix_catalog_cache_entries_expires_at'),
        'catalog_cache_entries', ['expires_at'], unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f('ix_catalog_cache_entries_expires_at'),
                  table_name='catalog_cache_entries')
    op.drop_index(op.f('ix_catalog_cache_entries_cache_key'),
                  table_name='catalog_cache_entries')
    op.drop_table('catalog_cache_entries')