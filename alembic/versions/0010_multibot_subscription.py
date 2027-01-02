"""Подписка на отдельного персонального бота."""

import sqlalchemy as sa

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Старые подключения уже были оплачены. NULL означает бессрочный доступ.
    op.add_column("personal_bots", sa.Column("subscription_until", sa.BigInteger(), nullable=True))


def downgrade() -> None:
    if op.get_bind().scalar(sa.text("SELECT 1 FROM personal_bots WHERE subscription_until IS NOT NULL LIMIT 1")):
        raise RuntimeError("Откат снял бы ограничения оплаченных сроков")
    op.drop_column("personal_bots", "subscription_until")
