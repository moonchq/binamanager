"""Миграции PostgreSQL. Адрес читается только из окружения."""

import asyncio
import os

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from alembic import context
from bot.models import Base


def migrate(conn):
    context.configure(connection=conn, target_metadata=Base.metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


async def run():
    engine = create_async_engine(os.environ["DATABASE_URL"], hide_parameters=True)
    if engine.dialect.name != "postgresql":
        raise RuntimeError("Для Alembic требуется PostgreSQL")
    try:
        async with engine.begin() as conn:
            await conn.execute(text("SELECT pg_advisory_xact_lock(526441209)"))
            await conn.run_sync(migrate)
    finally:
        await engine.dispose()


asyncio.run(run())
