"""PostgreSQL с Alembic и совместимость со старыми файлами SQLite."""

from __future__ import annotations

import os

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

from .models import Base


def _ensure_dir(url: str) -> None:
    prefix = "sqlite+aiosqlite:///"
    if url.startswith(prefix):
        path = url[len(prefix) :]
        if path and path != ":memory:":
            folder = os.path.dirname(os.path.abspath(path))
            os.makedirs(folder, exist_ok=True)


async def create_engine(url: str) -> AsyncEngine:
    if url.startswith("postgresql+asyncpg://"):
        from alembic.config import Config
        from alembic.script import ScriptDirectory
        from sqlalchemy import text

        engine = create_async_engine(
            url,
            pool_pre_ping=True,
            pool_size=8,
            max_overflow=8,
            pool_timeout=10,
            hide_parameters=True,
            connect_args={"command_timeout": 30, "server_settings": {"timezone": "UTC"}},
        )
        try:
            async with engine.connect() as conn:
                version = await conn.scalar(text("SELECT version_num FROM alembic_version"))
                if version != ScriptDirectory.from_config(Config("alembic.ini")).get_current_head():
                    raise RuntimeError("Обновите схему командой alembic upgrade head")
        except Exception:
            await engine.dispose()
            raise
        return engine
    if not url.startswith("sqlite+aiosqlite:///"):
        raise ValueError("Ожидается DATABASE_URL для asyncpg или aiosqlite")
    _ensure_dir(url)
    engine = create_async_engine(url)

    @event.listens_for(engine.sync_engine, "connect")
    def _pragmas(dbapi_conn, _record):  # pragma: no cover - простая настройка
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")  # чтение не ждёт записи
        cur.execute("PRAGMA synchronous=NORMAL")  # в WAL безопасно и намного быстрее FULL
        cur.execute("PRAGMA busy_timeout=5000")
        cur.execute("PRAGMA temp_store=MEMORY")
        cur.execute("PRAGMA cache_size=-16000")  # 16 МБ страниц в памяти
        cur.execute("PRAGMA mmap_size=67108864")  # чтение базы через mmap, до 64 МБ
        cur.close()

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(_add_missing_columns)
    return engine


def _add_missing_columns(conn) -> None:
    """Простая миграция: новые столбцы добавляются в существующие таблицы
    (create_all создаёт только недостающие таблицы)."""
    for table in Base.metadata.sorted_tables:
        existing = {row[1] for row in conn.exec_driver_sql(f'PRAGMA table_info("{table.name}")')}
        for column in table.columns:
            if column.name in existing:
                continue
            ddl = column.type.compile(dialect=conn.dialect)
            value = conn.dialect.ddl_compiler(conn.dialect, None).get_column_default_string(column)
            default = f" DEFAULT {value}" if value else ""
            conn.exec_driver_sql(f'ALTER TABLE "{table.name}" ADD COLUMN "{column.name}" {ddl}{default}')


async def optimize(engine: AsyncEngine) -> None:
    """При остановке: SQLite обновляет статистику индексов, если это нужно."""
    async with engine.begin() as conn:
        await conn.exec_driver_sql("PRAGMA optimize")


def make_sessionmaker(engine: AsyncEngine) -> async_sessionmaker:
    return async_sessionmaker(engine, expire_on_commit=False)
