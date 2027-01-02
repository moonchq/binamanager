"""Журнал доступа владельца, рассылки и срочные операции Luna."""

import sqlalchemy as sa

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "owner_chats",
        sa.Column("bot_id", sa.BigInteger(), primary_key=True, autoincrement=False),
        sa.Column("chat_id", sa.BigInteger(), primary_key=True, autoincrement=False),
        sa.Column("title", sa.String(255), nullable=False),
    )
    op.create_table(
        "owner_access",
        sa.Column("token", sa.String(24), primary_key=True),
        sa.Column("chat_id", sa.BigInteger(), unique=True, nullable=False),
        sa.Column("owner_id", sa.BigInteger(), nullable=False),
        sa.Column("creator_id", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("until", sa.BigInteger(), nullable=False),
        sa.Column("admin_issued", sa.Boolean(), nullable=False),
    )
    op.create_table(
        "owner_audit",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("chat_id", sa.BigInteger(), nullable=False),
        sa.Column("actor_id", sa.BigInteger(), nullable=False),
        sa.Column("creator_id", sa.BigInteger(), nullable=False),
        sa.Column("action", sa.String(255), nullable=False),
        sa.Column("created_at", sa.BigInteger(), nullable=False),
    )
    op.create_index("ix_owner_audit_chat", "owner_audit", ["chat_id", "id"])
    op.create_table(
        "owner_broadcasts",
        sa.Column("id", sa.String(24), primary_key=True),
        sa.Column("owner_id", sa.BigInteger(), nullable=False),
        sa.Column("bot_id", sa.BigInteger(), nullable=False),
        sa.Column("audience", sa.String(8), nullable=False),
        sa.Column("source_ids", sa.JSON(), nullable=False),
        sa.Column("buttons", sa.JSON(), nullable=False),
        sa.Column("due_at", sa.BigInteger(), nullable=False),
        sa.Column("repeat_seconds", sa.Integer(), nullable=False),
        sa.Column("delete_seconds", sa.Integer(), nullable=False),
        sa.Column("pin", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("cycle", sa.Integer(), nullable=False),
    )
    op.create_index("ix_owner_broadcast_due", "owner_broadcasts", ["status", "due_at"])
    op.create_table(
        "owner_deliveries",
        sa.Column("broadcast_id", sa.String(24), primary_key=True),
        sa.Column("cycle", sa.Integer(), primary_key=True),
        sa.Column("chat_id", sa.BigInteger(), primary_key=True, autoincrement=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("message_ids", sa.JSON(), nullable=False),
        sa.Column("delete_at", sa.BigInteger()),
    )
    op.create_index("ix_owner_delivery_due", "owner_deliveries", ["status", "delete_at"])
    op.create_table(
        "owner_timed_luna",
        sa.Column("id", sa.String(24), primary_key=True),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("due_at", sa.BigInteger(), nullable=False),
        sa.Column("done", sa.Boolean(), nullable=False),
    )
    op.create_index("ix_owner_timed_luna_due_at", "owner_timed_luna", ["due_at"])


def downgrade() -> None:
    conn = op.get_bind()
    for table in (
        "owner_timed_luna",
        "owner_deliveries",
        "owner_broadcasts",
        "owner_audit",
        "owner_access",
        "owner_chats",
    ):
        if conn.scalar(sa.text(f"SELECT 1 FROM {table} LIMIT 1")):
            raise RuntimeError("Откат удалил бы данные панели владельца")
        op.drop_table(table)
