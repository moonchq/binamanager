"""Сохранять отправленные напоминания о подписке."""

import sqlalchemy as sa

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("personal_bots", sa.Column("subscription_reminder_days", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("personal_bots", "subscription_reminder_days")
