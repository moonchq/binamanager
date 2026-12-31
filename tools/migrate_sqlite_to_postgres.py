"""Проверка и перенос в пустой PostgreSQL. По умолчанию откат всей транзакции."""

import argparse
import asyncio
import os
import sqlite3
import tempfile
from pathlib import Path

import asyncpg
from sqlalchemy import String, func, select, text
from sqlalchemy.exc import SQLAlchemyError

from bot.database import create_engine
from bot.models import Base


def snapshot(source: Path, dest: Path):
    original = sqlite3.connect(source.resolve(strict=True).as_uri() + "?mode=ro", uri=True)
    copy = sqlite3.connect(dest)
    try:
        original.backup(copy)
        if copy.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("integrity_check")
        tables = {r[0] for r in copy.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"groups", "wallets", "luna_tx", "personal_bots"} <= tables:
            raise ValueError("Неподдерживаемая версия базы")
        if tables - set(Base.metadata.tables) - {"sqlite_sequence"}:
            raise ValueError("Неизвестные таблицы")
        for table in Base.metadata.sorted_tables:
            fields = {r[1] for r in copy.execute(f'PRAGMA table_info("{table.name}")')}
            if fields - set(table.columns.keys()):
                raise ValueError("Неизвестные поля")
    finally:
        original.close()
        copy.close()


async def migrate(source: Path, url: str, apply=False):
    if not url.startswith("postgresql+asyncpg://"):
        raise ValueError("Требуется PostgreSQL")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "snapshot.db"
        await asyncio.to_thread(snapshot, source, path)
        src = await create_engine(f"sqlite+aiosqlite:///{path}")
        dst = await create_engine(url)
        tables = Base.metadata.sorted_tables
        counts = {}
        try:
            async with src.connect() as read, dst.begin() as write:
                await write.execute(text("SET LOCAL lock_timeout='5s'"))
                names = ", ".join(f'"{t.name}"' for t in tables)
                await write.exec_driver_sql(f"LOCK TABLE {names} IN ACCESS EXCLUSIVE MODE")
                for table in tables:
                    if await write.scalar(select(func.count()).select_from(table)):
                        raise ValueError("Целевая база не пуста")
                for table in tables:
                    stmt = select(table)
                    rows = await read.stream(stmt)
                    count = 0
                    async for batch in rows.mappings().partitions(500):
                        await write.execute(table.insert(), [dict(r) for r in batch])
                        count += len(batch)
                    counts[table.name] = count
                    keys = list(table.primary_key)
                    order = [k.collate("C") if isinstance(k.type, String) else k for k in keys]
                    original = await read.stream(stmt.order_by(*keys))
                    copied = await write.stream(stmt.order_by(*order))
                    async for chunk in original.partitions(500):
                        if list(chunk) != list(await copied.fetchmany(len(chunk))):
                            raise ValueError(f"Расхождение {table.name}")
                    if await copied.fetchone() is not None:
                        raise ValueError("Лишние записи")
                    col = table.autoincrement_column
                    if col is not None:
                        seq = await write.scalar(
                            text("SELECT pg_get_serial_sequence(:t,:c)"), {"t": table.name, "c": col.name}
                        )
                        if seq:
                            maximum = await write.scalar(select(func.max(col)))
                            next_id = max(1, (maximum or 0) + 1)
                            await write.exec_driver_sql(f"ALTER SEQUENCE {seq} RESTART WITH {next_id}")
                if not apply:
                    await write.rollback()
            return counts
        finally:
            await src.dispose()
            await dst.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    try:
        result = asyncio.run(migrate(args.source, os.environ["DATABASE_URL"], args.apply))
    except (
        SQLAlchemyError,
        asyncpg.PostgresError,
        sqlite3.Error,
        OSError,
        ValueError,
        RuntimeError,
        KeyError,
        OverflowError,
        TypeError,
    ) as exc:
        raise SystemExit(f"Перенос прерван ({type(exc).__name__}). Проверьте схему, доступ и пустоту цели.") from None
    print("Перенесено" if args.apply else "Проверено с откатом", result)
