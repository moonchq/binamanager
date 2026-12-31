"""Панель настройки действующей лестницы наказаний per-group."""

from __future__ import annotations

import datetime as dt

from aiogram.methods import AnswerCallbackQuery, EditMessageText
from aiogram.types import CallbackQuery, Chat, Message, User

from bot.services.punishments import rules_from_setting

from . import test_e2e
from .test_e2e import ADMIN, GROUP, USER

world = test_e2e.world


def _cb(data: str, user_id: int = ADMIN) -> dict:
    return {"callback_query": CallbackQuery(
        id=f"pun-{user_id}-{data}",
        from_user=User(id=user_id, is_bot=False, first_name=f"u{user_id}"),
        chat_instance="x",
        data=data,
        message=Message(
            message_id=1, date=dt.datetime.now(), chat=Chat(id=user_id, type="private")
        ),
    )}


def _html(call) -> str:
    return call.rich_message.html if call.rich_message else (call.text or "")


def _callbacks(call) -> set[str]:
    return {
        button.callback_data
        for row in call.reply_markup.inline_keyboard
        for button in row
        if button.callback_data
    }


async def test_group_panel_opens_real_punishment_editor(world):
    session, app, feed, message = world
    await feed(_cb(f"pa:{GROUP}:mod"))
    edit = session.of(EditMessageText)[-1]
    assert f"pa:{GROUP}:penalties" in _callbacks(edit)

    await feed(_cb(f"pa:{GROUP}:penalties"))
    overview = session.of(EditMessageText)[-1]
    html = _html(overview)
    assert "Наказания" in html
    assert all(label in html for label in ("Мат", "18+", "Спам и флуд", "Другие"))
    assert f"pr:{GROUP}:k:ad" not in _callbacks(overview)
    assert f"pr:{GROUP}:k:mat" in _callbacks(overview)


async def test_punishment_ladder_is_saved_and_group_specific(world):
    session, app, feed, message = world
    await app.repo.register_group(-100333, "Другая группа")
    await feed(_cb(f"pr:{GROUP}:k:mat"))
    await feed(_cb(f"pr:{GROUP}:l:mat:1"))
    level = session.of(EditMessageText)[-1]
    assert "Удалить" in _callbacks(level) or "warn" in str(_callbacks(level))

    await feed(_cb(f"pr:{GROUP}:a:mat:1:w"))
    setting = await app.repo.get_punishment_setting(GROUP, "mat")
    rules = rules_from_setting(setting, "mat")
    assert rules.enabled and rules.level_for(1).action == "warn"
    assert (await app.repo.get_punishment_setting(-100333, "mat")) is None

    await feed(_cb(f"pr:{GROUP}:l:mat:2"))
    await feed(_cb(f"pr:{GROUP}:a:mat:2:m"))
    await feed(_cb(f"pr:{GROUP}:mute:mat:2:600"))
    setting = await app.repo.get_punishment_setting(GROUP, "mat")
    rules = rules_from_setting(setting, "mat")
    assert rules.level_for(2).action == "mute"
    assert rules.level_for(2).mute_duration == 600

    # Category switches persist and do not overwrite its ladder.
    await feed(_cb(f"pr:{GROUP}:toggle:mat"))
    setting = await app.repo.get_punishment_setting(GROUP, "mat")
    rules = rules_from_setting(setting, "mat")
    assert not rules.enabled and rules.level_for(1).action == "warn"
    await feed(_cb(f"pr:{GROUP}:toggle:mat"))
    assert rules_from_setting(await app.repo.get_punishment_setting(GROUP, "mat"), "mat").enabled


async def test_punishment_callback_rechecks_group_permissions(world):
    session, app, feed, message = world
    await feed(_cb(f"pr:{GROUP}:k:mat", USER))
    alerts = [item for item in session.of(AnswerCallbackQuery) if item.show_alert]
    assert alerts
    assert (await app.repo.get_punishment_setting(GROUP, "mat")) is None


async def test_punishment_level_limits_are_validated(world):
    session, app, feed, message = world
    await feed(_cb(f"pr:{GROUP}:a:mat:9:b"))
    assert [a for a in session.of(AnswerCallbackQuery) if a.show_alert]
    assert (await app.repo.get_punishment_setting(GROUP, "mat")) is None
