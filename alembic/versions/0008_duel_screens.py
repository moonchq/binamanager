"""Новые экраны дуэли и рейтинг по группам."""

import sqlalchemy as sa

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

BACKFILL = """
INSERT INTO duel_chat_stats (group_id, user_id, wins, losses)
SELECT group_id, user_id, SUM(wins), SUM(losses)
FROM (
    SELECT group_id, first_id AS user_id,
           CASE WHEN turn = 1 THEN 1 ELSE 0 END AS wins,
           CASE WHEN turn = 0 THEN 1 ELSE 0 END AS losses
    FROM duels WHERE status = 'finished'
    UNION ALL
    SELECT group_id, second_id AS user_id,
           CASE WHEN turn = 0 THEN 1 ELSE 0 END AS wins,
           CASE WHEN turn = 1 THEN 1 ELSE 0 END AS losses
    FROM duels WHERE status = 'finished'
) AS played
GROUP BY group_id, user_id
"""


def upgrade() -> None:
    op.add_column("duels", sa.Column("thread_id", sa.BigInteger()))
    op.add_column("duels", sa.Column("new_screen", sa.Boolean(), server_default="0", nullable=False))
    op.create_table(
        "duel_chat_stats",
        sa.Column("group_id", sa.BigInteger(), primary_key=True, autoincrement=False),
        sa.Column("user_id", sa.BigInteger(), primary_key=True, autoincrement=False),
        sa.Column("wins", sa.BigInteger(), nullable=False),
        sa.Column("losses", sa.BigInteger(), nullable=False),
    )
    op.execute(BACKFILL)


def downgrade() -> None:
    if op.get_bind().scalar(sa.text("SELECT 1 FROM duel_chat_stats LIMIT 1")):
        raise RuntimeError("Откат удалил бы статистику по группам")
    op.drop_table("duel_chat_stats")
    op.drop_column("duels", "new_screen")
    op.drop_column("duels", "thread_id")
