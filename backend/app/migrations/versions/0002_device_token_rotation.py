"""Cihaz token döndürme sütunları

Revision ID: 0002
Revises: 0001
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("devices") as b:
        b.add_column(sa.Column("token_prev_hash", sa.String(64), nullable=True))
        b.add_column(sa.Column("token_prev_until", sa.DateTime(timezone=True), nullable=True))
        b.add_column(sa.Column("token_rotated_at", sa.DateTime(timezone=True), nullable=True))
        b.create_index("ix_devices_token_prev_hash", ["token_prev_hash"])


def downgrade() -> None:
    with op.batch_alter_table("devices") as b:
        b.drop_index("ix_devices_token_prev_hash")
        b.drop_column("token_rotated_at")
        b.drop_column("token_prev_until")
        b.drop_column("token_prev_hash")
