"""initial schema

Revision ID: 0001_initial
Revises:
Create Date: 2026-02-14

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("reveal_at", sa.DateTime(), nullable=True),
        sa.Column("budget_rub", sa.Integer(), nullable=False),
    )
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("token", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("about", sa.Text(), nullable=False),
        sa.Column("wishes", sa.Text(), nullable=False, server_default=""),
        sa.Column("budget_confirmed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("telegram_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("token", name="uq_users_token"),
        sa.UniqueConstraint("telegram_id", name="uq_users_telegram_id"),
    )
    op.create_index("ix_users_token", "users", ["token"])

    op.create_table(
        "pairs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("giver_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("recipient_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("giver_id", name="uq_pairs_giver"),
    )
    op.create_index("ix_pairs_giver_id", "pairs", ["giver_id"])
    op.create_index("ix_pairs_recipient_id", "pairs", ["recipient_id"])

    op.create_table(
        "messages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("pair_id", sa.Integer(), sa.ForeignKey("pairs.id"), nullable=False),
        sa.Column("sender_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("read_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_messages_pair_id", "messages", ["pair_id"])


def downgrade() -> None:
    op.drop_index("ix_messages_pair_id", table_name="messages")
    op.drop_table("messages")
    op.drop_index("ix_pairs_recipient_id", table_name="pairs")
    op.drop_index("ix_pairs_giver_id", table_name="pairs")
    op.drop_table("pairs")
    op.drop_index("ix_users_token", table_name="users")
    op.drop_table("users")
    op.drop_table("settings")
