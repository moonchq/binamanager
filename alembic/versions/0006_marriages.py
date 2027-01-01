"""Браки и настройки группы."""

import sqlalchemy as sa

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("groups", sa.Column("marriage_price", sa.Integer(), server_default="0", nullable=False))
    op.add_column("groups", sa.Column("marriage_auto", sa.Boolean(), server_default="0", nullable=False))
    op.create_table(
        "marriages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("group_id", sa.BigInteger(), nullable=False),
        sa.Column("first_id", sa.BigInteger(), nullable=False),
        sa.Column("second_id", sa.BigInteger(), nullable=False),
        sa.Column("first_name", sa.String(128), nullable=False),
        sa.Column("second_name", sa.String(128), nullable=False),
        sa.Column("started_at", sa.BigInteger(), nullable=False),
        sa.Column("expires_at", sa.BigInteger(), nullable=False),
        sa.Column("ended_at", sa.BigInteger()),
        sa.CheckConstraint("first_id < second_id", name="marriage_ordered_pair"),
    )
    op.create_index("ix_marriage_first", "marriages", ["group_id", "first_id"])
    op.create_index("ix_marriage_second", "marriages", ["group_id", "second_id"])


def downgrade() -> None:
    if op.get_bind().scalar(sa.text("SELECT 1 FROM marriages LIMIT 1")):
        raise RuntimeError("Откат удалил бы историю браков")
    op.drop_table("marriages")
    op.drop_column("groups", "marriage_auto")
    op.drop_column("groups", "marriage_price")
