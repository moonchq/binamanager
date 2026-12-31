"""«Пинг» и резервные копии."""

from __future__ import annotations

import datetime as dt
import gzip
import sqlite3

from aiogram.methods import GetMe, SendDocument, SendMessage

from bot.backup import list_backups, make_backup
from bot.handlers import service
from bot.handlers.service import PING_WORDS, _normalize

from . import test_e2e
from .test_e2e import ADMIN, GROUP, USER
from .test_moderation import _replies

world = test_e2e.world
OWNER = 7000000001


def _is_ping(text: str) -> bool:
    words, marked = _normalize(text, "testbot")
    return words in PING_WORDS and (marked or words not in ("бот", "жив", "живой"))


def test_ping_aliases():
    for text in (
        "пинг",
        "Пинг!",
        "/ping",
        "/ping@testbot",
        "!пинг",
        ".ping",
        "понг",
        "бот?",
        "бот жив?",
        "ты жив",
        "живой?",
        "PING",
    ):
        assert _is_ping(text), text
    for text in ("бот", "жив", "пинг понг играем", "/ping@otherbot", "пингвин"):
        assert not _is_ping(text), text


def test_backup_is_consistent_and_rotated(tmp_path):
    db = tmp_path / "bot.db"
    con = sqlite3.connect(db)
    con.execute("create table t(x)")
    con.execute("insert into t values (42)")
    con.commit()
    for day in range(1, 10):
        make_backup(db, keep=3, now=dt.datetime(2026, 12, day, 4, 0))
    backups = list_backups(db)
    assert [p.name for p in backups] == [
        "bot-2026-12-09_04-00.db.gz",
        "bot-2026-12-08_04-00.db.gz",
        "bot-2026-12-07_04-00.db.gz",
    ]
    restored = tmp_path / "restored.db"
    restored.write_bytes(gzip.decompress(backups[0].read_bytes()))
    assert sqlite3.connect(restored).execute("select x from t").fetchone() == (42,)
    con.close()


async def test_ping_in_private_and_group(world):
    session, _app, feed, message = world
    service._pauses._data.clear()
    await feed(message(USER, USER, "пинг"))
    assert session.of(GetMe) and "Понг" in session.of(SendMessage)[-1].text
    # в группе: админ получает ответ, второй пинг сразу — пауза
    await feed(message(GROUP, ADMIN, "пинг"))
    assert "Понг" in _replies(session)[-1]
    n = len(_replies(session))
    await feed(message(GROUP, ADMIN, "пинг"))
    assert len(_replies(session)) == n
    # «бот» без вопроса — обычное слово
    calls = len(session.of(GetMe))
    await feed(message(USER, USER, "бот"))
    assert len(session.of(GetMe)) == calls


async def test_owner_gets_backup(world, tmp_path):
    session, app, feed, message = world
    app.perms.owner_ids = frozenset({OWNER})
    db = tmp_path / "bot.db"
    sqlite3.connect(db).close()
    app.db_path = db
    await feed(message(OWNER, OWNER, "бэкап"))
    assert session.of(SendDocument) and list_backups(db)
    # не владелец — «бэкап» не работает
    docs = len(session.of(SendDocument))
    await feed(message(USER, USER, "бэкап"))
    assert len(session.of(SendDocument)) == docs


async def test_ping_is_one_line_and_stays(world):
    session, app, feed, message = world
    service._pauses._data.clear()  # пауза от прошлого теста
    await feed(message(GROUP, ADMIN, "пинг"))
    text = _replies(session)[-1]
    assert text.count("\n") == 0 and "мс" in text and "работаю" in text
    assert not app.tidy._timers  # ни ответ, ни команда не удаляются


def test_bot_descriptions_fit_telegram_limits():
    from bot import texts

    assert len(texts.BOT_DESCRIPTION) <= 512
    assert len(texts.BOT_SHORT_DESCRIPTION) <= 120
