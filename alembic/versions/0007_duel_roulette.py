"""Дуэли и статистика игроков."""

import sqlalchemy as sa

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "duels",
        sa.Column("id", sa.String(24), primary_key=True),
        sa.Column("group_id", sa.BigInteger(), nullable=False),
        sa.Column("bot_id", sa.BigInteger(), nullable=False),
        sa.Column("message_id", sa.BigInteger()),
        sa.Column("first_id", sa.BigInteger(), nullable=False),
        sa.Column("second_id", sa.BigInteger(), nullable=False),
        sa.Column("first_name", sa.String(128), nullable=False),
        sa.Column("second_name", sa.String(128), nullable=False),
        sa.Column("stake", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("deadline", sa.BigInteger(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("render_after", sa.BigInteger()),
        sa.Column("turn", sa.Integer(), nullable=False),
        sa.Column("chamber", sa.Integer(), nullable=False),
        sa.Column("bullets", sa.Integer(), nullable=False),
        sa.Column("spins", sa.Integer(), nullable=False),
        sa.Column("event", sa.String(16), nullable=False),
        sa.Column("automatic", sa.Boolean(), nullable=False),
    )
    op.create_index("ix_duel_group_status", "duels", ["group_id", "status"])
    op.create_index("ix_duel_deadline", "duels", ["status", "deadline"])
    op.create_index("ix_duel_render", "duels", ["render_after"])
    op.create_table(
        "duel_stats",
        sa.Column("user_id", sa.BigInteger(), primary_key=True, autoincrement=False),
        sa.Column("wins", sa.BigInteger(), nullable=False),
        sa.Column("losses", sa.BigInteger(), nullable=False),
    )


def downgrade() -> None:
    conn = op.get_bind()
    if conn.scalar(sa.text("SELECT 1 FROM duels LIMIT 1")) or conn.scalar(sa.text("SELECT 1 FROM duel_stats LIMIT 1")):
        raise RuntimeError("Откат удалил бы историю или незавершённые ставки")
    op.drop_table("duel_stats")
    op.drop_table("duels")
