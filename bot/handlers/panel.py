"""Inline-кнопки: панель настроек в личке и кнопка «Подключить защиту» в группе.
Каждое нажатие заново проверяет, что нажавший — администратор группы."""

from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery

from .. import keyboards as kb
from .. import texts
from ..context import AppContext
from ..services.adconfig import THRESHOLDS
from ..services.permissions import missing_group_rights
from ..services.ranks import TITLES
from .common import admin_groups, can_configure, connect_group, is_group_owner, menu, render_status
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
    await app.gw.edit_message(cb.message.chat.id, cb.message.message_id, text, markup)


async def _show_panel(cb: CallbackQuery, app: AppContext, gid: int) -> None:
    group = await app.repo.get_group(gid)
    resources = await app.repo.list_resources(gid)
    await _edit(cb, app, texts.panel(group, resources), kb.panel(group))


async def _leave_input(cb: CallbackQuery, app: AppContext, state: FSMContext) -> None:
    """Выходим из режима ввода. Если внизу были кнопки выбора канала или
    пользователя — возвращаем главное меню (короткой строкой «Отменено»)."""
    current = await state.get_state()
    if current is None:
        return
    await state.clear()
    if current in PICKER_STATES:
        await app.tidy.anchor(cb.message.chat.id, texts.CANCELLED, menu(app, cb.from_user.id))


# ---------- группа: кнопка «Подключить защиту» ----------
@router.callback_query(F.data.startswith("gs:"))
async def connect_from_group(cb: CallbackQuery, app: AppContext) -> None:
    gid = int(cb.data.split(":", 1)[1])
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
    try:
        _, gid_s, bot_s = cb.data.split(":")
        gid, bot_id = int(gid_s), int(bot_s)
    except ValueError:
        await cb.answer()
        return
    if not await app.ranks.allowed(gid, cb.from_user.id, "trust"):
        await cb.answer(texts.NOT_AD_DENIED, show_alert=True)
        return
    await app.repo.add_trusted(gid, bot_id, cb.from_user.id)
    await app.repo.forget_ad_marks(gid, bot_id)
    if cb.message is not None:
        body = cb.message.html_text if cb.message.text else ""
        await app.gw.edit_message(cb.message.chat.id, cb.message.message_id,
                                  body + texts.not_ad_done(cb.from_user.full_name), None)
    await cb.answer(texts.NOT_AD_ANSWER)
    log.info("Не реклама: бот %s доверенный в %s (%s)", bot_id, gid, cb.from_user.id)


# ---------- личка: панель ----------
@router.callback_query(F.data == "pg")
async def list_groups(cb: CallbackQuery, app: AppContext, state: FSMContext) -> None:
    await _leave_input(cb, app, state)
    groups = await admin_groups(app, cb.from_user.id)
    if not groups:
        await cb.answer(texts.NO_GROUPS_ALERT, show_alert=True)
        return
    await _edit(cb, app, texts.choose_group(), kb.groups(groups))
    await cb.answer()


@router.callback_query(F.data.startswith("pn:"))
async def open_panel(cb: CallbackQuery, app: AppContext, state: FSMContext) -> None:
    gid = int(cb.data.split(":", 1)[1])
    if not await _authorized(cb, app, gid):
        return
    await _leave_input(cb, app, state)
    await _show_panel(cb, app, gid)
    await cb.answer()


@router.callback_query(F.data.startswith("pa:"))
async def panel_action(cb: CallbackQuery, app: AppContext, state: FSMContext) -> None:
    gid, action = _parse(cb.data)
    if not await _authorized(cb, app, gid):
        return
    group = await app.repo.get_group(gid)
    chat_id = cb.message.chat.id

    if action == "home":
        await _show_panel(cb, app, gid)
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
        await _edit(cb, app, texts.spam_view(group), kb.panel_spam(group))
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
        await _edit(cb, app, await render_status(app, group), kb.panel_back(gid, "home", texts.BACK_BTN))
        await cb.answer()
        return
    if action == "tsub":
        await app.repo.update_group(gid, sub_enabled=not group.sub_enabled)
        fresh = await app.repo.get_group(gid)
        await _edit(cb, app, texts.settings_view(fresh), kb.panel_settings(fresh))
        await cb.answer(texts.toggle_note(texts.MODULE_SUBSCRIPTION, not group.sub_enabled))
        return
    if action == "tflood":
        group = await app.repo.update_group(gid, flood_enabled=not group.flood_enabled)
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
            await state.update_data(group_id=gid)
            await _edit(cb, app, "Отправьте полный список ID ботов через пробел (до 100) "
                        "или 0 для очистки. Сейчас: " + (group.ads_allow or "пусто"), kb.back(gid))
            await cb.answer()
            return
        changes = {
            "tads": {"ads_enabled": not group.ads_enabled},
            "adlevel": {"ads_level": (group.ads_level + 1) % len(THRESHOLDS)},
            "adwatch": {"ads_observe": not group.ads_observe},
        }
        fresh = await app.repo.update_group(gid, **changes[action])
        await _edit(cb, app, texts.spam_view(fresh), kb.panel_spam(fresh))
        await cb.answer()
        return
    if action in ("tmat", "tnsfw", "tvoice"):
        field, name = {"tmat": ("mat_enabled", texts.MODULE_MAT),
                       "tnsfw": ("nsfw_enabled", texts.MODULE_NSFW),
                       "tvoice": ("voice_text_enabled", texts.MODULE_VOICE)}[action]
        on = not getattr(group, field)
        if action == "tvoice" and on and app.speech is None:
            await cb.answer(texts.VOICE_NO_KEY, show_alert=True)
            return
        await app.repo.update_group(gid, **{field: on})
        fresh = await app.repo.get_group(gid)
        await _edit(cb, app, texts.spam_view(fresh), kb.panel_spam(fresh))
        note = texts.NSFW_VISION_NOTE if action == "tnsfw" and on and app.vision is None else ""
        await cb.answer(texts.toggle_note(name, on, note))
        return
    if action == "logoff":
        await app.repo.update_group(gid, log_chat_id=None)
        await _leave_input(cb, app, state)
        await _show_panel(cb, app, gid)
        await cb.answer(texts.JOURNAL_OFF)
        return
    if action in ("drop", "dropy"):
        if not await is_group_owner(app, gid, cb.from_user.id):
            await cb.answer(texts.DROP_OWNER_ONLY, show_alert=True)
            return
        await _leave_input(cb, app, state)
        if action == "drop":
            await _edit(cb, app, texts.drop_ask(group.title), kb.drop_confirm(gid))
            await cb.answer()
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
        await state.update_data(group_id=gid)
        await _edit(cb, app, texts.ASK_RESOURCE, kb.back(gid))
        app.tidy.junk(chat_id, await app.gw.send_message(chat_id, texts.PICK_RESOURCE, kb.pick_resource()))
    elif action == "trust":
        await state.set_state(PanelInput.trusted)
        await state.update_data(group_id=gid)
        await _edit(cb, app, texts.ASK_TRUSTED, kb.back(gid))
        app.tidy.junk(chat_id, await app.gw.send_message(chat_id, texts.PICK_TRUSTED, kb.pick_trusted()))
    elif action == "cth":
        await state.set_state(PanelInput.captcha)
        await state.update_data(group_id=gid)
        await _edit(cb, app, texts.ask_captcha(group), kb.captcha_presets(gid))
    elif action == "warns":
        await _edit(cb, app, texts.warns_view(group), kb.warn_presets(group))
    elif action == "ranks":
        await _edit(cb, app, texts.ranks_view(group, await app.ranks.staff(gid), TITLES), kb.panel_back(gid, "people"))
    elif action == "log":
        await state.set_state(PanelInput.journal)
        await state.update_data(group_id=gid)
        await _edit(cb, app, texts.journal_view(group), kb.journal(group))
        app.tidy.junk(chat_id, await app.gw.send_message(chat_id, texts.PICK_LOG, kb.pick_log()))
    elif action == "mute":
        await state.set_state(PanelInput.mute)
        await state.update_data(group_id=gid)
        await _edit(cb, app, texts.ask_mute(group), kb.mute_presets(group))
    await cb.answer()


@router.callback_query(F.data.startswith("pv:"))
async def preset_value(cb: CallbackQuery, app: AppContext, state: FSMContext) -> None:
    try:
        _, gid_s, kind, a, b = cb.data.split(":")
        gid, a, b = int(gid_s), int(a), int(b)
    except ValueError:
        await cb.answer()
        return
    if not await _authorized(cb, app, gid):
        return
    group = await app.repo.get_group(gid)
    if kind == "c":
        problem = validate_captcha(group, a, b)
        fields = dict(captcha_threshold=a, flood_window=b)
    elif kind == "w":
        ok = (a, b) in kb.WARN_PRESETS
        problem = None if ok else texts.UNKNOWN_OPTION
        fields = dict(warn_limit=a, warn_mute_minutes=b)
    else:
        problem = validate_mute(group, a, b)
        fields = dict(mute_threshold=a, mute_minutes=b)
    if problem:
        await cb.answer(problem, show_alert=True)
        return
    group = await app.repo.update_group(gid, **fields)
    await state.clear()
    if kind == "c":  # строгость антифлуда — остаёмся в разделе антифлуда
        await _edit(cb, app, texts.flood_view(group), kb.flood_menu(group))
    else:
        await _show_panel(cb, app, gid)
    await cb.answer(texts.SAVED)


@router.callback_query(F.data.startswith("pd:"))
async def delete_resource(cb: CallbackQuery, app: AppContext) -> None:
    gid, rid = _parse(cb.data)
    if not await _authorized(cb, app, gid):
        return
    removed = await app.repo.delete_resource(gid, int(rid))
    await cb.answer(texts.DELETED if removed else texts.ALREADY_DELETED)
    resources = await app.repo.list_resources(gid)
    if resources:
        await _edit(cb, app, texts.DELETE_PROMPT, kb.delete_resources(gid, resources))
    else:
        group = await app.repo.get_group(gid)
        await _edit(cb, app, texts.resources_view(group, resources), kb.resources_menu(gid, 0))
