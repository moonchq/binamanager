"""Inline-кнопки: панель настроек в личке и кнопка «Подключить защиту» в группе.
Каждое нажатие заново проверяет, что нажавший — администратор группы."""

from __future__ import annotations

import logging
import secrets

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from .. import keyboards as kb
from .. import texts
from ..context import AppContext
from ..services.adconfig import THRESHOLDS
from ..services.permissions import missing_group_rights
from ..services.ranks import TITLES
from .common import (
    admin_groups,
    can_configure,
    connect_group,
    is_group_owner,
    menu,
    owns_group,
    render_status,
    require_group,
)
from .private import PICKER_STATES, PanelInput, validate_captcha, validate_mute
from .punishment_panel import overview as punishment_overview

log = logging.getLogger(__name__)
router = Router(name="panel")


def _parse(data: str) -> tuple[int, str]:
    _, gid, rest = data.split(":", 2)
    return int(gid), rest


async def _authorized(cb: CallbackQuery, app: AppContext, gid: int) -> bool:
    if cb.message is None or cb.message.chat.type != "private":
        await cb.answer(texts.PANEL_PRIVATE_ONLY, show_alert=True)
        return False
    if await app.repo.get_group(gid) is None:
        await cb.answer(texts.GROUP_NOT_CONNECTED, show_alert=True)
        return False
    if not await can_configure(app, gid, cb.from_user.id):
        await cb.answer(texts.NOT_SETTINGS_SHORT, show_alert=True)
        return False
    return True


async def _edit(cb: CallbackQuery, app: AppContext, text: str, markup) -> None:
    if cb.message is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    await app.gw.edit_message(cb.message.chat.id, cb.message.message_id, text, markup)


async def _ads_view(app: AppContext, group) -> str:
    try:
        rights = await app.perms.bot_rights(group.chat_id)
    except (TelegramAPIError, OSError):
        rights = None
    can_delete = rights.is_admin and rights.can_delete_messages if rights else None
    return texts.ads_view(group, can_delete)


async def protection_view(app, group):
    rights = await app.perms.bot_rights(group.chat_id)
    notes = []
    if not rights:
        notes.append("Права бота неизвестны.")
    else:
        if not rights.can_delete_messages:
            notes.append("🔴 Нет права удалять сообщения.")
        if group.flood_enabled and not rights.can_restrict_members:
            notes.append("🔴 Для мута нужно право ограничивать участников.")
    if app.speech is None:
        notes.append("Расшифровка недоступна на сервере.")
    if group.nsfw_enabled and app.vision is None:
        notes.append("Анализ фото и видео не подключён.")
    return texts.spam_view(group) + "".join(f"<p>{line}</p>" for line in notes)


async def _show_panel(cb: CallbackQuery, app: AppContext, gid: int, page: int = 0) -> None:
    group = require_group(await app.repo.get_group(gid))
    resources = await app.repo.list_resources(gid)
    await _edit(cb, app, texts.panel(group, resources, await app.perms.bot_rights(gid)), kb.panel(group, page))


async def _leave_input(cb: CallbackQuery, app: AppContext, state: FSMContext) -> None:
    """Выходим из режима ввода. Если внизу были кнопки выбора канала или
    пользователя — возвращаем главное меню (короткой строкой «Отменено»)."""
    if cb.message is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    current = await state.get_state()
    if current is None:
        return
    await state.clear()
    if current in PICKER_STATES:
        await app.tidy.anchor(cb.message.chat.id, texts.CANCELLED, menu(app, cb.from_user.id))


# ---------- группа: кнопка «Подключить защиту» ----------
@router.callback_query(F.data.startswith("gs:"))
async def connect_from_group(cb: CallbackQuery, app: AppContext) -> None:
    if cb.data is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    try:
        gid = int(cb.data.split(":", 1)[1])
    except ValueError:
        await cb.answer("Откройте группу заново.")
        return
    if cb.message is None or cb.message.chat.id != gid:
        await cb.answer()
        return
    if await app.repo.get_group(gid) is None and not await is_group_owner(app, gid, cb.from_user.id):
        await cb.answer(texts.CONNECT_OWNER_ONLY, show_alert=True)
        return
    group = await connect_group(app, gid, cb.message.chat.title or str(gid), cb.from_user.id, cb.from_user.full_name)
    need = missing_group_rights(await app.perms.bot_rights(gid))
    await _edit(cb, app, texts.setup_done(group, need), kb.open_settings(app.bot_username))
    await cb.answer(texts.CONNECT_DONE_DM)
    log.info("Группа %s подключена кнопкой (%s)", gid, cb.from_user.id)


# ---------- журнал: «Это не реклама» ----------
@router.callback_query(F.data.startswith("na:"))
async def not_an_ad(cb: CallbackQuery, app: AppContext) -> None:
    if cb.data is None or cb.message is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    try:
        _, gid_s, bot_s = cb.data.split(":")
        gid, bot_id = int(gid_s), int(bot_s)
    except ValueError:
        await cb.answer()
        return
    group = await app.repo.get_group(gid)
    if not group or not owns_group(app, group) or group.log_chat_id != cb.message.chat.id or bot_id <= 0:
        await cb.answer("Запись журнала устарела.", show_alert=True)
        return
    if not await app.ranks.allowed(gid, cb.from_user.id, "trust"):
        await cb.answer(texts.NOT_AD_DENIED, show_alert=True)
        return
    await app.repo.add_trusted(gid, bot_id, cb.from_user.id)
    await app.repo.forget_ad_marks(gid, bot_id)
    if isinstance(cb.message, Message):
        body = cb.message.html_text if cb.message.text else ""
        await app.gw.edit_message(
            cb.message.chat.id, cb.message.message_id, body + texts.not_ad_done(cb.from_user.full_name), None
        )
    await cb.answer(texts.NOT_AD_ANSWER)
    log.info("Не реклама: бот %s доверенный в %s (%s)", bot_id, gid, cb.from_user.id)


# ---------- личка: панель ----------
@router.callback_query(F.data.regexp(r"^pg(?::[0-9]{1,6})?$"))
async def list_groups(cb: CallbackQuery, app: AppContext, state: FSMContext) -> None:
    if cb.data is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    if not cb.message or cb.message.chat.type != "private":
        await cb.answer(texts.PANEL_PRIVATE_ONLY, show_alert=True)
        return
    await _leave_input(cb, app, state)
    groups = await admin_groups(app, cb.from_user.id)
    query = (await state.get_data()).get("group_query")
    if query and cb.data != "pg":
        groups = [g for g in groups if query in g.title.casefold() or query == str(g.chat_id)]
    elif query:
        await state.update_data(group_query="")
    page = int(cb.data.partition(":")[2] or 0)
    await state.update_data(group_page=page)
    await _edit(
        cb, app, f"Мои группы · {len(groups)}" if groups else texts.NO_GROUPS, kb.groups(groups, page, app.bot_username)
    )
    await cb.answer()


@router.callback_query(F.data.startswith("pn:"))
async def open_panel(cb: CallbackQuery, app: AppContext, state: FSMContext) -> None:
    if cb.data is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    try:
        gid = int(cb.data.split(":", 1)[1])
    except ValueError:
        await cb.answer("Откройте группу заново.")
        return
    if not await _authorized(cb, app, gid):
        return
    await _leave_input(cb, app, state)
    await _show_panel(cb, app, gid, (await state.get_data()).get("group_page", 0))
    await cb.answer()


@router.callback_query(F.data.startswith("pa:"))
async def panel_action(cb: CallbackQuery, app: AppContext, state: FSMContext) -> None:
    if cb.data is None or cb.message is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    try:
        gid, action = _parse(cb.data)
    except ValueError:
        await cb.answer("Экран устарел. Откройте настройки заново.", show_alert=True)
        return
    if not await _authorized(cb, app, gid):
        return
    group = require_group(await app.repo.get_group(gid))
    chat_id = cb.message.chat.id

    desired = None
    key, sep, value = action.partition(":")
    targets = {
        "tads": "ads_enabled",
        "adwatch": "ads_observe",
        "tvoice": "voice_text_enabled",
        "tnsfw": "nsfw_enabled",
        "tmat": "mat_enabled",
        "tflood": "flood_enabled",
        "tsub": "sub_enabled",
        "adlevel": "ads_level",
    }
    if sep and key in targets:
        if value not in ({str(i) for i in range(len(THRESHOLDS))} if key == "adlevel" else {"0", "1"}):
            await cb.answer("Откройте настройки заново.")
            return
        desired = int(value)
        if getattr(group, targets[key]) == desired:
            await cb.answer("Изменения уже сохранены.")
            return
        action = key
    if action == "perm" or action.startswith("perm:"):
        from .perms import permissions_view

        await permissions_view(cb, app, group, action)
        return
    if action == "prefix" or action.startswith("prefix:"):
        if action != "prefix":
            if action.count(":") != 2:
                await cb.answer("Откройте настройки заново.")
                return
            _, key, value = action.split(":")
            if key not in {"bang", "dot", "bare"} or value not in {"0", "1"}:
                await cb.answer("Откройте настройки заново.")
                return
            if key == "bare":
                group = require_group(await app.repo.update_group(gid, bare_commands=value == "1"))
            else:
                char = "!" if key == "bang" else "."
                enabled = set(group.command_prefixes)
                if value == "1":
                    enabled.add(char)
                else:
                    enabled.discard(char)
                group = require_group(await app.repo.update_group(gid, command_prefixes="".join(sorted(enabled))))
        await _edit(
            cb,
            app,
            "Префиксы команд\n\n/ действует всегда. Выберите дополнительные варианты. "
            "Короткие команды вроде !m требуют префикса.",
            kb.prefixes(group),
        )
        await cb.answer()
        return
    if action == "home":
        await _leave_input(cb, app, state)
        await _show_panel(cb, app, gid, (await state.get_data()).get("group_page", 0))
        await cb.answer()
        return
    if action == "mod":
        await _edit(cb, app, texts.moderation_view(group), kb.panel_moderation(group))
        await cb.answer()
        return
    if action == "penalties":
        text, markup = await punishment_overview(app, gid)
        await _edit(cb, app, text, markup)
        await cb.answer()
        return
    if action == "spam":
        await _edit(cb, app, await protection_view(app, group), kb.panel_spam(group))
        await cb.answer()
        return
    if action == "ads":
        await _edit(cb, app, await _ads_view(app, group), kb.panel_ads(group))
        await cb.answer()
        return
    if action == "people":
        await _edit(cb, app, texts.people_view(group), kb.panel_people(group))
        await cb.answer()
        return
    if action == "settings":
        await _edit(cb, app, texts.settings_view(group), kb.panel_settings(group))
        await cb.answer()
        return
    if action == "stats":
        await _edit(
            cb,
            app,
            await render_status(app, group),
            kb._kb([[kb._back_home(gid)]]),
        )
        await cb.answer()
        return
    if action == "tsub":
        await app.repo.update_group(gid, sub_enabled=not group.sub_enabled)
        fresh = require_group(await app.repo.get_group(gid))
        await _edit(cb, app, texts.settings_view(fresh), kb.panel_settings(fresh))
        await cb.answer(texts.toggle_note(texts.MODULE_SUBSCRIPTION, not group.sub_enabled))
        return
    if action == "tflood":
        group = require_group(await app.repo.update_group(gid, flood_enabled=not group.flood_enabled))
        await _edit(cb, app, texts.flood_view(group), kb.flood_menu(group))
        await cb.answer(texts.toggle_note(texts.MODULE_ANTIFLOOD, group.flood_enabled))
        return
    if action == "flood":
        await _edit(cb, app, texts.flood_view(group), kb.flood_menu(group))
        await cb.answer()
        return
    if action in {"tads", "adlevel", "adwatch", "adallow"}:
        if not await app.perms.is_admin(gid, cb.from_user.id, fresh=True):
            await cb.answer(texts.NOT_SETTINGS_SHORT, show_alert=True)
            return
        if action == "adallow":
            await state.set_state(PanelInput.adallow)
            await state.update_data(group_id=gid, owner_delegated=False)
            await _edit(
                cb,
                app,
                "Отправьте полный список ID ботов через пробел (до 100) "
                "или 0 для очистки. Сейчас: " + (group.ads_allow or "пусто"),
                kb.panel_back(gid, "ads"),
            )
            await cb.answer()
            return
        changes: dict[str, dict[str, int]] = {
            "tads": {"ads_enabled": not group.ads_enabled},
            "adlevel": {"ads_level": desired if desired is not None else (group.ads_level + 1) % len(THRESHOLDS)},
            "adwatch": {"ads_observe": not group.ads_observe},
        }
        fresh = require_group(await app.repo.update_group(gid, **changes[action]))
        await _edit(cb, app, await _ads_view(app, fresh), kb.panel_ads(fresh))
        await cb.answer()
        return
    if action in ("tmat", "tnsfw", "tvoice"):
        field, name = {
            "tmat": ("mat_enabled", texts.MODULE_MAT),
            "tnsfw": ("nsfw_enabled", texts.MODULE_NSFW),
            "tvoice": ("voice_text_enabled", texts.MODULE_VOICE),
        }[action]
        on = not getattr(group, field)
        if action == "tvoice" and on and app.speech is None:
            await cb.answer(texts.VOICE_NO_KEY, show_alert=True)
            return
        await app.repo.update_group(gid, **{field: on})
        fresh = require_group(await app.repo.get_group(gid))
        await _edit(cb, app, await protection_view(app, fresh), kb.panel_spam(fresh))
        note = texts.NSFW_VISION_NOTE if action == "tnsfw" and on and app.vision is None else ""
        await cb.answer(texts.toggle_note(name, on, note))
        return
    if action == "logoff":
        await app.repo.update_group(gid, log_chat_id=None)
        await _leave_input(cb, app, state)
        await _show_panel(cb, app, gid)
        await cb.answer(texts.JOURNAL_OFF)
        return
    if action in ("drop", "dropy") or action.startswith("dropy:"):
        pending = ("delete_group", gid, group.created_at, cb.from_user.id)
        if not await is_group_owner(app, gid, cb.from_user.id):
            await cb.answer(texts.DROP_OWNER_ONLY, show_alert=True)
            return
        await _leave_input(cb, app, state)
        if action == "drop":
            nonce = secrets.token_urlsafe(9)
            app.confirmations.set(pending, nonce, 120)
            await _edit(cb, app, texts.drop_ask(group.title), kb.drop_confirm(gid, nonce))
            await cb.answer()
            return
        if not app.confirmations.consume(pending, action.partition(":")[2]):
            await cb.answer("Подтверждение устарело. Откройте настройки заново.", show_alert=True)
            return
        await app.repo.delete_group(gid)
        await app.gw.leave_chat(gid)
        await _edit(cb, app, texts.group_deleted(group.title), kb.to_groups())
        await cb.answer(texts.GROUP_DELETED_ALERT)
        log.info("Группа %s удалена владельцем %s", gid, cb.from_user.id)
        return
    if action == "list":
        resources = await app.repo.list_resources(gid)
        await _edit(cb, app, texts.resources_view(group, resources), kb.resources_menu(gid, len(resources)))
    elif action == "status":
        await _edit(cb, app, await render_status(app, group), kb.back(gid))
    elif action == "del":
        resources = await app.repo.list_resources(gid)
        if not resources:
            await cb.answer(texts.LIST_EMPTY_RESOURCES, show_alert=True)
            return
        await _edit(cb, app, texts.DELETE_PROMPT, kb.delete_resources(gid, resources))
    elif action == "add":
        await state.set_state(PanelInput.resource)
        await state.update_data(group_id=gid, owner_delegated=False)
        await _edit(cb, app, texts.ASK_RESOURCE, kb.back(gid))
        app.tidy.junk(chat_id, await app.gw.send_message(chat_id, texts.PICK_RESOURCE, kb.pick_resource()))
    elif action == "trust":
        await state.set_state(PanelInput.trusted)
        await state.update_data(group_id=gid, owner_delegated=False)
        await _edit(cb, app, texts.ASK_TRUSTED, kb.back(gid))
        app.tidy.junk(chat_id, await app.gw.send_message(chat_id, texts.PICK_TRUSTED, kb.pick_trusted()))
    elif action == "cth":
        await state.set_state(PanelInput.captcha)
        await state.update_data(group_id=gid, owner_delegated=False)
        await _edit(cb, app, texts.ask_captcha(group), kb.captcha_presets(gid))
    elif action == "warns":
        await _edit(cb, app, texts.warns_view(group), kb.warn_presets(group))
    elif action == "ranks":
        await _edit(cb, app, texts.ranks_view(group, await app.ranks.staff(gid), TITLES), kb.panel_back(gid, "people"))
    elif action == "log":
        await state.set_state(PanelInput.journal)
        await state.update_data(group_id=gid, owner_delegated=False)
        await _edit(cb, app, texts.journal_view(group), kb.journal(group))
        app.tidy.junk(chat_id, await app.gw.send_message(chat_id, texts.PICK_LOG, kb.pick_log()))
    elif action == "mute":
        await state.set_state(PanelInput.mute)
        await state.update_data(group_id=gid, owner_delegated=False)
        await _edit(cb, app, texts.ask_mute(group), kb.mute_presets(group))
    else:
        await cb.answer("Экран устарел. Откройте настройки заново.", show_alert=True)
        return
    await cb.answer()


@router.callback_query(F.data.startswith("pv:"))
async def preset_value(cb: CallbackQuery, app: AppContext, state: FSMContext) -> None:
    if cb.data is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    try:
        _, gid_s, kind, first, second = cb.data.split(":")
        gid, a, b = int(gid_s), int(first), int(second)
    except ValueError:
        await cb.answer()
        return
    if not await _authorized(cb, app, gid):
        return
    group = require_group(await app.repo.get_group(gid))
    if kind == "c":
        problem = validate_captcha(group, a, b)
        fields = {"captcha_threshold": a, "flood_window": b}
    elif kind == "w":
        ok = (a, b) in kb.WARN_PRESETS
        problem = None if ok else texts.UNKNOWN_OPTION
        fields = {"warn_limit": a, "warn_mute_minutes": b}
    else:
        problem = validate_mute(group, a, b)
        fields = {"mute_threshold": a, "mute_minutes": b}
    if problem:
        await cb.answer(problem, show_alert=True)
        return
    group = require_group(await app.repo.update_group(gid, **fields))
    await state.clear()
    if kind == "c":  # строгость антифлуда — остаёмся в разделе антифлуда
        await _edit(cb, app, texts.flood_view(group), kb.flood_menu(group))
    else:
        await _show_panel(cb, app, gid)
    await cb.answer(texts.SAVED)


@router.callback_query(F.data.startswith("pd:"))
async def delete_resource(cb: CallbackQuery, app: AppContext) -> None:
    if cb.data is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    gid, rid = _parse(cb.data)
    if not await _authorized(cb, app, gid):
        return
    removed = await app.repo.delete_resource(gid, int(rid))
    await cb.answer(texts.DELETED if removed else texts.ALREADY_DELETED)
    resources = await app.repo.list_resources(gid)
    if resources:
        await _edit(cb, app, texts.DELETE_PROMPT, kb.delete_resources(gid, resources))
    else:
        group = require_group(await app.repo.get_group(gid))
        await _edit(cb, app, texts.resources_view(group, resources), kb.resources_menu(gid, 0))
