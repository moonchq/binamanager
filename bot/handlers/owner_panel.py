"""Панель создателя (/a): единый хаб управления ботом.

Разделы: группы, антимат, анти-18+, антиспам, антиреклама, система наказаний,
доверенные, журнал, мультиботы, экономика, настройки.

Все кнопки выполняют реальные действия. Доступ к панели — только фиксированному
DEV_ID основного бота (is_developer); OWNER_IDS, ранг группы и персональный
мультибот доступа не дают. Действия с группой ограничены принадлежностью этой
группы текущему боту.
"""

from __future__ import annotations

import logging
import time

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from .. import keyboards as kb
from .. import texts
from ..context import AppContext
from ..rich import esc
from ..services.punishments import (
    ACTIONS,
    VIOLATIONS,
    Level,
    Rules,
    describe_level,
    dump_levels,
    rules_from_setting,
)
from .common import is_developer, is_main_bot, owns_group, require_group

log = logging.getLogger(__name__)
router = Router(name="owner_panel")


class OwnerSearch(StatesGroup):
    query = State()


FIELDS = {
    "mat": ("mat_enabled", texts.MODULE_MAT),
    "nsfw": ("nsfw_enabled", texts.MODULE_NSFW),
    "ads": ("ads_enabled", texts.MODULE_ANTIADS),
    "flood": ("flood_enabled", texts.MODULE_ANTIFLOOD),
}
KINDS_ORDER = ("mat", "nsfw", "flood", "other")


async def _authorized(cb: CallbackQuery, app: AppContext) -> bool:
    if cb.message is None or cb.message.chat.type != "private":
        await cb.answer(texts.DEV_PANEL_PRIVATE_ONLY, show_alert=True)
        return False
    # Устаревшие кнопки лестницы наказаний за рекламу.
    parts = (cb.data or "").split(":")
    if len(parts) >= 4 and parts[1] in {"k", "e", "la", "lm", "lb", "lw", "rs"} and parts[3] == "ad":
        await cb.answer(texts.OWNER_UNKNOWN_KIND, show_alert=True)
        return False
    if not is_developer(app, cb.from_user.id):
        await cb.answer(texts.DEV_PANEL_ONLY_OWNER, show_alert=True)
        return False
    return True


async def _edit(cb: CallbackQuery, app: AppContext, text: str, markup) -> None:
    if cb.message is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    await app.gw.edit_message(cb.message.chat.id, cb.message.message_id, text, markup)


async def _groups(app: AppContext, user_id: int):
    return [group for group in await app.repo.list_groups() if owns_group(app, group)]


async def can_configure(app: AppContext, gid: int, user_id: int) -> bool:
    """В dev-панели group-rank не нужен: callback уже проверил owner ID.

    Ограничиваемся принадлежностью группы текущему боту, чтобы даже владелец
    не мог адресовать действие группе персонального/соседнего бота.
    """
    group = await app.repo.get_group(gid)
    return group is not None and owns_group(app, group)


async def _home_data(app: AppContext, user_id: int):
    """Данные главного экрана: группы, все мультиботы и статистика этого бота."""
    groups = await _groups(app, user_id)
    bots = await app.repo.list_all_personal_bots()
    balance = await app.repo.luna_balance(user_id)
    now = app.repo.now()
    bot_id = None if is_main_bot(app) else app.gw.bot_id
    stats = await app.repo.bot_stats(now - 86400, now - 30 * 86400, bot_id=bot_id)
    return groups, bots, balance, stats


async def open_owner_hub(app: AppContext, chat_id: int, user_id: int, name: str = "Владелец") -> None:
    groups, bots, balance, stats = await _home_data(app, user_id)
    await app.gw.send_message(
        chat_id,
        texts.owner_home(name, len(groups), len(bots), balance, stats, app.bot_username),
        kb.owner_home_kb(),
    )


async def _render_home(cb: CallbackQuery, app: AppContext) -> None:
    groups, bots, balance, stats = await _home_data(app, cb.from_user.id)
    await _edit(
        cb,
        app,
        texts.owner_home(cb.from_user.full_name, len(groups), len(bots), balance, stats, app.bot_username),
        kb.owner_home_kb(),
    )


async def _render_groups(cb: CallbackQuery, app: AppContext, page: int = 0) -> None:
    groups = await _groups(app, cb.from_user.id)
    page = max(0, min(page, max(0, (len(groups) - 1) // 8)))
    await _edit(cb, app, texts.owner_groups_list(groups, page), kb.owner_groups_kb(groups, page))


async def _render_group(cb: CallbackQuery, app: AppContext, gid: int) -> bool:
    if not await can_configure(app, gid, cb.from_user.id):
        await cb.answer(texts.NOT_SETTINGS_SHORT, show_alert=True)
        return False
    group = await app.repo.get_group(gid)
    if group is None:
        await cb.answer(texts.GROUP_NOT_CONNECTED, show_alert=True)
        return False
    trusted = await app.repo.count_trusted(gid)
    bots = len(await app.repo.list_bot_groups_by_group(gid))
    await _edit(cb, app, texts.owner_group_hub(group, trusted, bots, bool(group.log_chat_id)), kb.owner_group_kb(group))
    return True


async def _render_section(cb: CallbackQuery, app: AppContext, field: str) -> None:
    groups = await _groups(app, cb.from_user.id)
    label = FIELDS[field][1]
    await _edit(cb, app, texts.owner_section_prompt(field, label), kb.owner_section_kb(field, groups))


def ce_icon(field: str):
    from .. import emoji as ce

    return {"mat": ce.STOP, "nsfw": ce.LOCK, "ads": ce.TRASH, "flood": ce.SHIELD}.get(field, ce.GEAR)


async def _render_punish_groups(cb: CallbackQuery, app: AppContext) -> None:
    groups = await _groups(app, cb.from_user.id)
    if not groups:
        await _edit(cb, app, texts.owner_groups_list([]), kb.owner_punish_kb([]))
        return
    await _edit(cb, app, texts.owner_punish_groups_prompt(), kb.owner_punish_kb(groups))


async def _rules(app: AppContext, gid: int, kind: str) -> Rules:
    setting = await app.repo.get_punishment_setting(gid, kind)
    return rules_from_setting(setting, kind)


def _summary(rules: Rules) -> str:
    if not rules.enabled:
        return texts.OWNER_RULE_OFF
    if len(rules.levels) <= 1:
        return describe_level(rules.levels[0] if rules.levels else Level("delete_only"))
    first = describe_level(rules.levels[0])
    return f"{len(rules.levels)} {texts.OWNER_RULE_LADDER}{first}"


async def _render_punish(cb: CallbackQuery, app: AppContext, gid: int) -> bool:
    if not await can_configure(app, gid, cb.from_user.id):
        await cb.answer(texts.NOT_SETTINGS_SHORT, show_alert=True)
        return False
    group = require_group(await app.repo.get_group(gid))
    rows = []
    for kind in KINDS_ORDER:
        rows.append((kind, VIOLATIONS[kind], _summary(await _rules(app, gid, kind))))
    await _edit(cb, app, texts.owner_punish_overview(group, rows), kb.punish_kinds_kb(gid, rows))
    return True


def _reset_text(seconds: int) -> str:
    return texts.owner_reset_label(seconds)


async def _render_kind(cb: CallbackQuery, app: AppContext, gid: int, kind: str) -> bool:
    if kind not in KINDS_ORDER:
        await cb.answer(texts.OWNER_UNKNOWN_KIND, show_alert=True)
        return False
    if not await can_configure(app, gid, cb.from_user.id):
        await cb.answer(texts.NOT_SETTINGS_SHORT, show_alert=True)
        return False
    group = require_group(await app.repo.get_group(gid))
    rules = await _rules(app, gid, kind)
    lines = []
    for n in range(1, max(len(rules.levels), 4) + 1):
        level = rules.level_for(n)
        lines.append(f"<tr><td>{n}</td><td>{describe_level(level)}</td></tr>")
    await _edit(
        cb,
        app,
        texts.owner_punish_kind(group, kind, VIOLATIONS[kind], "".join(lines), _reset_text(rules.reset_interval)),
        kb.punish_kind_kb(gid, kind),
    )
    return True


async def _render_level(cb: CallbackQuery, app: AppContext, gid: int, kind: str, number: int) -> bool:
    if not await can_configure(app, gid, cb.from_user.id):
        await cb.answer(texts.NOT_SETTINGS_SHORT, show_alert=True)
        return False
    group = require_group(await app.repo.get_group(gid))
    rules = await _rules(app, gid, kind)
    level = rules.level_for(number)
    await _edit(
        cb,
        app,
        texts.owner_punish_level(group, VIOLATIONS[kind], number, describe_level(level)),
        kb.punish_level_kb(gid, kind, number, level.action, level.warn_limit),
    )
    return True


async def _save_level(app: AppContext, gid: int, kind: str, number: int, **changes) -> Level:
    """Прочитать/дополнить лестницу и сохранить изменённый уровень."""
    setting = await app.repo.get_punishment_setting(gid, kind)
    rules = rules_from_setting(setting, kind)
    levels = list(rules.levels)
    base = rules.level_for(number)
    while len(levels) < number:
        levels.append(Level(base.action, base.mute_duration, base.ban_duration, base.warn_limit))
    cur = levels[number - 1]
    level = Level(
        action=changes.get("action", cur.action),
        mute_duration=int(changes.get("mute_duration", cur.mute_duration)),
        ban_duration=int(changes.get("ban_duration", cur.ban_duration)),
        warn_limit=int(changes.get("warn_limit", cur.warn_limit)),
    )
    levels[number - 1] = level
    reset = rules.reset_interval
    first = levels[0]
    await app.repo.upsert_punishment_setting(
        gid,
        kind,
        action=first.action,
        mute_duration=first.mute_duration,
        ban_duration=first.ban_duration,
        warn_limit=first.warn_limit,
        reset_interval=reset,
        enabled=True,
        levels=dump_levels(levels),
    )
    return level


@router.callback_query(F.data == "ow:home")
async def ow_home(cb: CallbackQuery, app: AppContext, state: FSMContext) -> None:
    if not await _authorized(cb, app):
        return
    await state.clear()
    await _render_home(cb, app)
    await cb.answer()


@router.callback_query(F.data == "ow:g")
@router.callback_query(F.data.startswith("ow:g:"))
async def ow_groups(cb: CallbackQuery, app: AppContext, state: FSMContext) -> None:
    if cb.data is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    if not await _authorized(cb, app):
        return
    await state.clear()
    page = 0
    if cb.data != "ow:g":
        try:
            page = max(0, int(cb.data.rsplit(":", 1)[1]))
        except ValueError:
            await cb.answer(texts.OWNER_BAD_PAGE, show_alert=True)
            return
    await _render_groups(cb, app, page)
    await cb.answer()


@router.callback_query(F.data.startswith("ow:o:"))
async def ow_group(cb: CallbackQuery, app: AppContext, state: FSMContext) -> None:
    if cb.data is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    if not await _authorized(cb, app):
        return
    await state.clear()
    gid = int(cb.data.split(":")[2])
    if await _render_group(cb, app, gid):
        await cb.answer()


@router.callback_query(F.data.startswith("ow:sec:"))
async def ow_section(cb: CallbackQuery, app: AppContext) -> None:
    if cb.data is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    if not await _authorized(cb, app):
        return
    field = cb.data.split(":")[2]
    if field not in FIELDS:
        await cb.answer(texts.OWNER_SECTION_MISSING, show_alert=True)
        return
    await _render_section(cb, app, field)
    await cb.answer()


@router.callback_query(F.data.startswith("ow:t:"))
async def ow_toggle(cb: CallbackQuery, app: AppContext) -> None:
    if cb.data is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    if not await _authorized(cb, app):
        return
    try:
        _, _, gid_s, field = cb.data.split(":")
        gid = int(gid_s)
    except ValueError:
        await cb.answer()
        return
    if field not in FIELDS:
        await cb.answer(texts.OWNER_SECTION_MISSING, show_alert=True)
        return
    if not await can_configure(app, gid, cb.from_user.id):
        await cb.answer(texts.NOT_SETTINGS_SHORT, show_alert=True)
        return
    group = await app.repo.get_group(gid)
    if group is None:
        await cb.answer(texts.GROUP_NOT_CONNECTED, show_alert=True)
        return
    if field == "ads" and not await app.perms.is_admin(gid, cb.from_user.id, fresh=True):
        await cb.answer(texts.NOT_SETTINGS_SHORT, show_alert=True)
        return
    name, label = FIELDS[field]
    on = not getattr(group, name)
    await app.repo.update_group(gid, **{name: on})
    await _render_group(cb, app, gid)
    await cb.answer(texts.toggle_full(label, on))


@router.callback_query(F.data == "ow:punish")
async def ow_punish(cb: CallbackQuery, app: AppContext, state: FSMContext) -> None:
    if not await _authorized(cb, app):
        return
    await state.clear()
    await _render_punish_groups(cb, app)
    await cb.answer()


@router.callback_query(F.data.startswith("ow:p:"))
async def ow_punish_group(cb: CallbackQuery, app: AppContext) -> None:
    if cb.data is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    if not await _authorized(cb, app):
        return
    gid = int(cb.data.split(":")[2])
    if await _render_punish(cb, app, gid):
        await cb.answer()


@router.callback_query(F.data.startswith("ow:k:"))
async def ow_kind(cb: CallbackQuery, app: AppContext) -> None:
    if cb.data is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    if not await _authorized(cb, app):
        return
    _, _, gid_s, kind = cb.data.split(":")
    if await _render_kind(cb, app, int(gid_s), kind):
        await cb.answer()


@router.callback_query(F.data.startswith("ow:e:"))
async def ow_level(cb: CallbackQuery, app: AppContext) -> None:
    if cb.data is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    if not await _authorized(cb, app):
        return
    _, _, gid_s, kind, n_s = cb.data.split(":")
    if await _render_level(cb, app, int(gid_s), kind, int(n_s)):
        await cb.answer()


@router.callback_query(F.data.startswith("ow:la:"))
async def ow_level_action(cb: CallbackQuery, app: AppContext) -> None:
    if cb.data is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    if not await _authorized(cb, app):
        return
    try:
        _, _, gid_s, kind, n_s, code = cb.data.split(":")
        gid, number = int(gid_s), int(n_s)
    except ValueError:
        await cb.answer()
        return
    action = kb.LEVEL_CODE_ACTIONS.get(code)
    if action not in ACTIONS:
        await cb.answer(texts.OWNER_UNKNOWN_ACTION, show_alert=True)
        return
    if not await can_configure(app, gid, cb.from_user.id):
        await cb.answer(texts.NOT_SETTINGS_SHORT, show_alert=True)
        return
    await _save_level(app, gid, kind, number, action=action)
    await _render_level(cb, app, gid, kind, number)
    await cb.answer(texts.owner_punish_saved())


@router.callback_query(F.data.startswith("ow:lm:"))
async def ow_level_mute(cb: CallbackQuery, app: AppContext) -> None:
    if cb.data is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    if not await _authorized(cb, app):
        return
    try:
        _, _, gid_s, kind, n_s, sec_s = cb.data.split(":")
        gid, number, seconds = int(gid_s), int(n_s), int(sec_s)
    except ValueError:
        await cb.answer()
        return
    if seconds < 0 or seconds > 366 * 86400:
        await cb.answer(texts.OWNER_BAD_DURATION, show_alert=True)
        return
    if not await can_configure(app, gid, cb.from_user.id):
        await cb.answer(texts.NOT_SETTINGS_SHORT, show_alert=True)
        return
    await _save_level(app, gid, kind, number, mute_duration=seconds)
    await _render_level(cb, app, gid, kind, number)
    await cb.answer(texts.owner_mute_saved(seconds))


@router.callback_query(F.data.startswith("ow:lb:"))
async def ow_level_ban(cb: CallbackQuery, app: AppContext) -> None:
    if cb.data is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    if not await _authorized(cb, app):
        return
    try:
        _, _, gid_s, kind, n_s, sec_s = cb.data.split(":")
        gid, number, seconds = int(gid_s), int(n_s), int(sec_s)
    except ValueError:
        await cb.answer()
        return
    if seconds < 0 or seconds > 366 * 86400:
        await cb.answer(texts.OWNER_BAD_DURATION, show_alert=True)
        return
    if not await can_configure(app, gid, cb.from_user.id):
        await cb.answer(texts.NOT_SETTINGS_SHORT, show_alert=True)
        return
    await _save_level(app, gid, kind, number, ban_duration=seconds)
    await _render_level(cb, app, gid, kind, number)
    await cb.answer(texts.OWNER_BAN_SAVED)


@router.callback_query(F.data.startswith("ow:lw:"))
async def ow_level_warn_limit(cb: CallbackQuery, app: AppContext) -> None:
    if cb.data is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    if not await _authorized(cb, app):
        return
    try:
        _, _, gid_s, kind, n_s, limit_s = cb.data.split(":")
        gid, number, limit = int(gid_s), int(n_s), int(limit_s)
    except ValueError:
        await cb.answer()
        return
    if not 1 <= limit <= 20:
        await cb.answer(texts.OWNER_BAD_WARN_LIMIT, show_alert=True)
        return
    if not await can_configure(app, gid, cb.from_user.id):
        await cb.answer(texts.NOT_SETTINGS_SHORT, show_alert=True)
        return
    await _save_level(app, gid, kind, number, warn_limit=limit)
    await _render_level(cb, app, gid, kind, number)
    await cb.answer(f"{texts.OWNER_WARN_LIMIT_SAVED_PREFIX}: {limit}")


@router.callback_query(F.data.startswith("ow:rs:"))
async def ow_reset(cb: CallbackQuery, app: AppContext) -> None:
    if cb.data is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    if not await _authorized(cb, app):
        return
    try:
        _, _, gid_s, kind, sec_s = cb.data.split(":")
        gid, seconds = int(gid_s), int(sec_s)
    except ValueError:
        await cb.answer()
        return
    if not await can_configure(app, gid, cb.from_user.id):
        await cb.answer(texts.NOT_SETTINGS_SHORT, show_alert=True)
        return
    setting = await app.repo.get_punishment_setting(gid, kind)
    rules = rules_from_setting(setting, kind)
    levels = list(rules.levels)
    first = levels[0] if levels else Level("delete_only")
    await app.repo.upsert_punishment_setting(
        gid,
        kind,
        action=first.action,
        mute_duration=first.mute_duration,
        ban_duration=first.ban_duration,
        warn_limit=first.warn_limit,
        reset_interval=max(0, seconds),
        enabled=True,
        levels=dump_levels(levels) if len(levels) > 1 else setting.levels if setting else None,
    )
    await _render_kind(cb, app, gid, kind)
    await cb.answer(texts.OWNER_RESET_SAVED)


@router.callback_query(F.data == "ow:trusted")
async def ow_trusted_groups(cb: CallbackQuery, app: AppContext) -> None:
    if not await _authorized(cb, app):
        return
    groups = await _groups(app, cb.from_user.id)
    await _edit(cb, app, texts.owner_trusted_prompt(), kb.owner_pick_group_kb("ow:tr", groups))
    await cb.answer()


@router.callback_query(F.data == "ow:journal")
async def ow_journal_groups(cb: CallbackQuery, app: AppContext) -> None:
    if not await _authorized(cb, app):
        return
    groups = await _groups(app, cb.from_user.id)
    await _edit(cb, app, texts.owner_journal_prompt(), kb.owner_pick_group_kb("ow:jl", groups))
    await cb.answer()


@router.callback_query(F.data.startswith("ow:tr:"))
async def ow_trusted(cb: CallbackQuery, app: AppContext, state: FSMContext) -> None:
    if cb.data is None or cb.message is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    if not await _authorized(cb, app):
        return
    from .private import PanelInput

    gid = int(cb.data.split(":")[2])
    if not await can_configure(app, gid, cb.from_user.id):
        await cb.answer(texts.NOT_SETTINGS_SHORT, show_alert=True)
        return
    await state.set_state(PanelInput.trusted)
    await state.update_data(group_id=gid)
    await _edit(cb, app, texts.ASK_TRUSTED, kb.back(gid))
    app.tidy.junk(
        cb.message.chat.id, await app.gw.send_message(cb.message.chat.id, texts.PICK_TRUSTED, kb.pick_trusted())
    )
    await cb.answer()


@router.callback_query(F.data.startswith("ow:jl:"))
async def ow_journal(cb: CallbackQuery, app: AppContext, state: FSMContext) -> None:
    if cb.data is None or cb.message is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    if not await _authorized(cb, app):
        return
    from .private import PanelInput

    gid = int(cb.data.split(":")[2])
    if not await can_configure(app, gid, cb.from_user.id):
        await cb.answer(texts.NOT_SETTINGS_SHORT, show_alert=True)
        return
    group = require_group(await app.repo.get_group(gid))
    await state.set_state(PanelInput.journal)
    await state.update_data(group_id=gid)
    await _edit(cb, app, texts.journal_view(group), kb.journal(group))
    app.tidy.junk(cb.message.chat.id, await app.gw.send_message(cb.message.chat.id, texts.PICK_LOG, kb.pick_log()))
    await cb.answer()


@router.callback_query(F.data == "ow:eco")
async def ow_economy(cb: CallbackQuery, app: AppContext) -> None:
    if not await _authorized(cb, app):
        return
    from ..services.botmanager import BOT_PRICE

    balance = await app.repo.luna_balance(cb.from_user.id)
    txs = await app.repo.list_bot_transactions(cb.from_user.id, 10)
    await _edit(cb, app, texts.economy_view(balance, BOT_PRICE, txs), kb.owner_economy_kb())
    await cb.answer()


@router.callback_query(F.data == "ow:set")
async def ow_settings(cb: CallbackQuery, app: AppContext) -> None:
    if not await _authorized(cb, app):
        return
    from .selfcare import _memory_mb

    now = app.repo.now()
    bot_id = None if is_main_bot(app) else app.gw.bot_id
    stats = await app.repo.bot_stats(now - 86400, now - 30 * 86400, bot_id=bot_id)
    db_mb = app.db_path.stat().st_size / 2**20 if app.db_path and app.db_path.exists() else None
    await _edit(
        cb,
        app,
        texts.owner_stats(stats, time.monotonic() - app.started, _memory_mb(), db_mb, app.bot_username),
        kb.owner_settings_kb(is_main_bot(app)),
    )
    await cb.answer()


def _users_markup(rows, page: int, total: int):
    buttons = []
    for row in rows:
        name = row.first_name or str(row.user_id)
        handle = f"@{row.username}" if row.username else texts.OWNER_NO_USERNAME
        buttons.append(
            [kb._btn(f"{name[:28]} · {handle[:20]}", ce_icon("other"), callback_data=f"ow:usr:{row.user_id}")]
        )
    nav = []
    if page:
        nav.append(kb._btn(texts.OWNER_BTN_PREV, kb.ce.BACK, callback_data=f"ow:users:{page - 1}"))
    if (page + 1) * 10 < total:
        nav.append(kb._btn(texts.OWNER_BTN_NEXT, kb.ce.NEXT, callback_data=f"ow:users:{page + 1}"))
    if nav:
        buttons.append(nav)
    buttons.append([kb._btn(texts.OWNER_BTN_SEARCH, ce_icon("other"), callback_data="ow:users:search")])
    buttons.append([kb._btn(texts.OWNER_BTN_BACK, kb.ce.BACK, callback_data="ow:home")])
    return kb._kb(buttons)


async def _render_users(cb: CallbackQuery, app: AppContext, state: FSMContext, page: int = 0) -> None:
    data = await state.get_data()
    query = data.get("owner_user_query")
    total = await app.repo.count_bot_users(query)
    page = max(0, min(page, max(0, (total - 1) // 10)))
    rows = await app.repo.list_bot_users(query, limit=10, offset=page * 10)
    await _edit(cb, app, texts.owner_users_view(total, query, page, bool(rows)), _users_markup(rows, page, total))


@router.callback_query(F.data == "ow:users")
@router.callback_query(F.data.startswith("ow:users:"))
async def ow_users(cb: CallbackQuery, app: AppContext, state: FSMContext) -> None:
    if cb.data is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    if not await _authorized(cb, app):
        return
    parts = cb.data.split(":")
    if len(parts) == 3 and parts[2] == "search":
        await state.set_state(OwnerSearch.query)
        await state.update_data(owner_user_query=None)
        await _edit(
            cb,
            app,
            texts.OWNER_SEARCH_PROMPT,
            kb._kb([[kb._btn(texts.OWNER_BTN_CANCEL, kb.ce.CROSS, callback_data="ow:users")]]),
        )
        await cb.answer()
        return
    try:
        page = int(parts[2]) if len(parts) == 3 else 0
    except ValueError:
        await cb.answer(texts.OWNER_BAD_PAGE, show_alert=True)
        return
    if len(parts) == 2:
        await state.clear()
        await state.update_data(owner_user_query=None)
    await _render_users(cb, app, state, page)
    await cb.answer()


@router.message(OwnerSearch.query, F.chat.type == "private")
async def owner_user_search(message: Message, app: AppContext, state: FSMContext) -> None:
    if message.from_user is None:
        return
    if not is_developer(app, message.from_user.id):
        await state.clear()
        await app.tidy.transient(message.chat.id, texts.DEV_PANEL_ONLY_OWNER)
        return
    query = (message.text or "").strip()
    if not query or len(query) > 64:
        await app.gw.send_message(message.chat.id, texts.OWNER_SEARCH_TOO_LONG)
        return
    await state.clear()
    await state.update_data(owner_user_query=query)
    total = await app.repo.count_bot_users(query)
    rows = await app.repo.list_bot_users(query, limit=10)
    await app.gw.send_message(
        message.chat.id, texts.owner_search_results(query, total, bool(rows)), _users_markup(rows, 0, total)
    )


@router.callback_query(F.data.startswith("ow:usr:"))
async def ow_user_detail(cb: CallbackQuery, app: AppContext) -> None:
    if cb.data is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    if not await _authorized(cb, app):
        return
    try:
        user_id = int(cb.data.split(":")[2])
    except (IndexError, ValueError):
        await cb.answer(texts.OWNER_BAD_USER, show_alert=True)
        return
    rows = await app.repo.list_bot_users(str(user_id), limit=1)
    if not rows:
        await cb.answer(texts.OWNER_USER_NOT_FOUND, show_alert=True)
        return
    user = rows[0]
    history = await app.repo.user_punishment_history(user_id, limit=8)
    started = (
        time.strftime("%d.%m.%Y", time.localtime(user.started_at)) if user.started_at else texts.OWNER_ROLE_UNKNOWN
    )
    recent = []
    for item in history:
        group = await app.repo.get_group(item.group_id)
        group_name = group.title if group else str(item.group_id)
        kind = VIOLATIONS.get(item.violation_kind, item.violation_kind)
        recent.append(f"<li>{esc(group_name)} · {esc(kind)} · #{item.violation_number} · {esc(item.reason)}</li>")
    html = texts.owner_user_detail(
        user.user_id,
        user.first_name,
        user.username,
        started,
        await app.repo.user_group_count(user_id),
        await app.repo.luna_balance(user_id),
        recent,
    )
    await _edit(
        cb,
        app,
        html,
        kb._kb(
            [
                [kb._btn(texts.OWNER_BTN_TO_USERS, kb.ce.BACK, callback_data="ow:users")],
                [kb._btn(texts.OWNER_BTN_TO_PANEL, kb.ce.GEAR, callback_data="ow:home")],
            ]
        ),
    )
    await cb.answer()


@router.message(
    F.chat.type == "private",
    F.text.func(lambda t: isinstance(t, str) and t.strip().lower() in {texts.OWNER_WORD, texts.OWNER_WORD_ALT}),
)
async def owner_word(message: Message, app: AppContext) -> None:
    if message.from_user is None:
        return
    if not is_developer(app, message.from_user.id):
        await app.tidy.transient(message.chat.id, texts.DEV_PANEL_ONLY_OWNER)
        return
    await open_owner_hub(app, message.chat.id, message.from_user.id, message.from_user.full_name)
