"""Текст правил и наблюдаемая активность для чистки групп."""

import sqlalchemy as sa

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("groups", sa.Column("rules_text", sa.Text()))
    op.add_column("group_members", sa.Column("joined_at", sa.BigInteger()))
    op.add_column("group_members", sa.Column("last_message_at", sa.BigInteger()))


def downgrade() -> None:
    op.drop_column("group_members", "last_message_at")
    op.drop_column("group_members", "joined_at")
    op.drop_column("groups", "rules_text")
