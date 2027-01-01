"""Централизованные счета XTR, без изменения старых зачислений."""

import sqlalchemy as sa

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("luna_tx", "external_id", existing_type=sa.String(128), type_=sa.Text())
    op.create_table(
        "star_orders",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("source_bot_id", sa.BigInteger(), nullable=False),
        sa.Column("receiver_bot_id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("product", sa.String(24), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("stars", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("checkout_id", sa.Text()),
        sa.Column("charge_id", sa.Text(), unique=True),
        sa.Column("created_at", sa.BigInteger(), nullable=False),
        sa.Column("notify_at", sa.BigInteger()),
        sa.CheckConstraint("amount > 0 AND stars > 0", name="star_order_positive"),
    )
    op.create_index("ix_star_receipts", "star_orders", ["notify_at"])


def downgrade() -> None:
    conn = op.get_bind()
    if conn.scalar(sa.text("SELECT 1 FROM star_orders LIMIT 1")) or conn.scalar(
        sa.text("SELECT 1 FROM luna_tx WHERE length(external_id)>128 LIMIT 1")
    ):
        raise RuntimeError("Откат удалил бы заказы или обрезал ID платежей")
    op.drop_table("star_orders")
    op.alter_column("luna_tx", "external_id", existing_type=sa.Text(), type_=sa.String(128))
