"""Резервная копия через python -m bot.backup.

PostgreSQL сохраняется локально через pg_dump с проверкой pg_restore.
SQLite использует backup API и прежнюю настройку BACKUP_TO_TELEGRAM.
Ротация оставляет BACKUP_KEEP свежих файлов.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import gzip
import logging
import os
import shutil
import sqlite3
import tempfile
from pathlib import Path

from aiogram.exceptions import TelegramAPIError

log = logging.getLogger(__name__)

PREFIX = "bot-"
SUFFIX = ".db.gz"


def db_path(database_url: str) -> Path | None:
    """Путь к файлу SQLite из DATABASE_URL (None — база не в файле)."""
    prefix = "sqlite+aiosqlite:///"
    if not database_url.startswith(prefix):
        return None
    path = database_url[len(prefix) :]
    return None if not path or path == ":memory:" else Path(path).resolve()


def backup_dir(db: Path) -> Path:
    return db.parent / "backups"


def make_backup(db: Path, keep: int = 7, now: dt.datetime | None = None) -> Path:
    """Целостная копия базы, сжатая gzip. Старые копии сверх keep удаляются."""
    folder = backup_dir(db)
    folder.mkdir(parents=True, exist_ok=True)
    stamp = (now or dt.datetime.now()).strftime("%Y-%m-%d_%H-%M")
    target = folder / f"{PREFIX}{stamp}{SUFFIX}"
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        raw = Path(tmp) / "copy.db"
        src = sqlite3.connect(db)
        dst = sqlite3.connect(raw)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        with open(raw, "rb") as fin, gzip.open(target, "wb", compresslevel=6) as fout:
            shutil.copyfileobj(fin, fout)
    os.chmod(target, 0o600)  # в базе токен Telegraph и данные участников
    for old in list_backups(db)[keep:]:
        old.unlink(missing_ok=True)
    return target


def list_backups(db: Path) -> list[Path]:
    """Копии, новые первыми."""
    folder = backup_dir(db)
    if not folder.is_dir():
        return []
    return sorted(folder.glob(f"{PREFIX}*{SUFFIX}"), reverse=True)


def caption(path: Path) -> str:
    size = path.stat().st_size / 1024
    return f"Резервная копия базы · {path.name}\n{size:.0f} КБ. Восстановление — в docs/backups.md."


async def send_to_owners(token: str, owner_ids: frozenset[int], path: Path) -> int:
    """Прислать копию владельцам в личку. Возвращает, скольким дошло."""
    from aiogram import Bot
    from aiogram.types import FSInputFile

    sent = 0
    bot = Bot(token)
    try:
        for uid in sorted(owner_ids):
            try:
                await bot.send_document(uid, FSInputFile(path), caption=caption(path), disable_notification=True)
                sent += 1
            except (
                TelegramAPIError,
                OSError,
                RuntimeError,
                ValueError,
            ) as e:  # владелец не открывал личку и т.п. — одна попытка
                log.warning("Копия владельцу %s не отправлена: %s", uid, type(e).__name__)
    finally:
        await bot.session.close()
    return sent


def postgres_backup(database_url: str, keep: int = 7) -> Path:
    """Снимок custom format без пароля в argv. Архив виден после проверки."""
    import subprocess

    from sqlalchemy.engine import make_url

    url = make_url(database_url)
    root = Path(os.getenv("BACKUP_DIR", "data/backups"))
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    env = {
        "PATH": os.environ["PATH"],
        "PGHOST": url.host or "localhost",
        "PGPORT": str(url.port or 5432),
        "PGUSER": url.username or "",
        "PGPASSWORD": url.password or "",
        "PGDATABASE": url.database or "",
        "PGCONNECT_TIMEOUT": "10",
        "PGSSLMODE": str(url.query.get("ssl", "prefer")),
    }
    with tempfile.NamedTemporaryFile(dir=root, delete=False) as file:
        tmp = Path(file.name)
    try:
        for args in (
            ["pg_dump", "--no-password", "--format=custom", "--file", str(tmp)],
            ["pg_restore", "--file=/dev/null", str(tmp)],
        ):
            subprocess.run(args, env=env, check=True, timeout=3600, stderr=subprocess.DEVNULL)
        now = dt.datetime.now(dt.UTC)
        path = root / f"bina-{now:%Y%m%d-%H%M%S-%f}.dump"
        tmp.replace(path)
        for old in sorted(root.glob("bina-*.dump"), reverse=True)[max(1, keep) :]:
            old.unlink(missing_ok=True)
        return path
    finally:
        tmp.unlink(missing_ok=True)


def main() -> None:
    from dotenv import load_dotenv

    load_dotenv()
    url = os.getenv("DATABASE_URL", "")
    if url.startswith("postgresql+asyncpg://"):
        print(postgres_backup(url, int(os.getenv("BACKUP_KEEP", "7"))))
        return
    from .config import load_config

    cfg = load_config()
    logging.basicConfig(level=cfg.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    db = db_path(cfg.database_url)
    if db is None or not db.exists():
        raise SystemExit("База не найдена. Проверьте DATABASE_URL.")
    keep = int(os.getenv("BACKUP_KEEP", "7"))
    path = make_backup(db, keep)
    log.info("Копия: %s (%.0f КБ)", path, path.stat().st_size / 1024)
    # Копия содержит чувствительные данные: получатель только фиксированный
    # разработчик из DEV_ID, а не произвольный список OWNER_IDS.
    recipients = frozenset({cfg.dev_id})
    if os.getenv("BACKUP_TO_TELEGRAM", "1") != "0" and recipients:
        sent = asyncio.run(send_to_owners(cfg.bot_token, recipients, path))
        log.info("Отправлено разработчику: %s из %s", sent, len(recipients))


if __name__ == "__main__":
    main()
