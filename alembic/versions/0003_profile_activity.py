"""profile activity

Revision ID: 0003
Revises: 0002
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("group_members", sa.Column("first_seen", sa.BigInteger(), server_default="0", nullable=False))
    op.create_table(
        "user_activity",
        sa.Column("user_id", sa.BigInteger(), autoincrement=False, nullable=False),
        sa.Column("group_id", sa.BigInteger(), autoincrement=False, nullable=False),
        sa.Column("day", sa.BigInteger(), autoincrement=False, nullable=False),
        sa.Column("messages", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("user_id", "group_id", "day"),
    )
    op.create_index("ix_user_activity_user_day", "user_activity", ["user_id", "day"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_user_activity_user_day", table_name="user_activity")
    op.drop_table("user_activity")
    op.drop_column("group_members", "first_seen")
