"""Личные сообщения: /start, /help, /setup, /status и ввод значений для панели."""

from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, MessageOriginUser

from .. import keyboards, texts
from ..context import AppContext
from ..services.captcha import Issue
from ..services.resources import ResourceError, parse_identifier, resolve
from .common import admin_groups, render_status

log = logging.getLogger(__name__)
router = Router(name="private")
router.message.filter(F.chat.type == "private")


class PanelInput(StatesGroup):
    resource = State()
    trusted = State()
    captcha = State()
    mute = State()


def _group_id_from(payload: str, prefix: str) -> int | None:
    if not payload.startswith(prefix):
        return None
    try:
        return int(payload[len(prefix):])
    except ValueError:
        return None


# ---------- /start ----------
@router.message(CommandStart())
async def start(message: Message, command: CommandObject, app: AppContext, state: FSMContext) -> None:
    await state.clear()
    user_id = message.from_user.id
    await app.repo.mark_started(user_id)
    payload = command.args or ""

    if (gid := _group_id_from(payload, "cap_")) is not None:
        await _start_captcha(app, gid, user_id)
        return
    if payload == "setup":
        await setup(message, app, state)
        return

    shown = False
    group_ids = [gid] if (gid := _group_id_from(payload, "sub_")) is not None else []
    if not group_ids:
        # Приветствие с правилами тех групп, где пользователя уже не пустило.
        group_ids = await app.repo.blocked_groups_for_user(user_id, limit=3)
        await app.gw.send_message(user_id, texts.welcome_generic(app.bot_username))
        shown = True
    for gid in group_ids:
        group = await app.repo.get_group(gid)
        if group is None:
            continue
        resources = await app.repo.list_resources(gid)
        kb = keyboards.resources(resources) if group.sub_enabled and resources else None
        await app.gw.send_message(user_id, texts.welcome_group(group, resources), kb)
        shown = True
    if not shown:
        await app.gw.send_message(user_id, texts.welcome_generic(app.bot_username))


async def _start_captcha(app: AppContext, group_id: int, user_id: int) -> None:
    group = await app.repo.get_group(group_id)
    if group is None or await app.repo.get_flood_state(group_id, user_id) != "suspicious":
        await app.gw.send_message(user_id, texts.CAPTCHA_NOT_NEEDED)
        return
    result = await app.captcha.issue(group_id, user_id, group.title, force=True)
    if result is Issue.LIMIT:
        await app.gw.send_message(user_id, texts.CAPTCHA_LIMIT)


@router.message(Command("help"))
async def help_cmd(message: Message, app: AppContext) -> None:
    await app.gw.send_message(message.chat.id, texts.help_private())


@router.message(Command("cancel"))
async def cancel(message: Message, app: AppContext, state: FSMContext) -> None:
    await state.clear()
    await app.gw.send_message(message.chat.id, texts.CANCELLED)


@router.message(Command("setup"))
async def setup(message: Message, app: AppContext, state: FSMContext) -> None:
    await state.clear()
    await app.repo.mark_started(message.from_user.id)
    groups = await admin_groups(app, message.from_user.id)
    if not groups:
        await app.gw.send_message(message.chat.id, texts.NO_GROUPS)
        return
    if len(groups) == 1:
        group = groups[0]
        resources = await app.repo.list_resources(group.chat_id)
        await app.gw.send_message(message.chat.id, texts.panel(group, resources), keyboards.panel(group))
        return
    await app.gw.send_message(message.chat.id, texts.CHOOSE_GROUP, keyboards.groups(groups))


@router.message(Command("status"))
async def status(message: Message, app: AppContext) -> None:
    groups = await admin_groups(app, message.from_user.id)
    if not groups:
        await app.gw.send_message(message.chat.id, texts.NO_GROUPS)
        return
    for group in groups[:5]:
        await app.gw.send_message(message.chat.id, await render_status(app, group))


# ---------- ввод значений из панели ----------
async def _target_group(message: Message, app: AppContext, state: FSMContext) -> int | None:
    """ID группы из состояния, если пользователь всё ещё её администратор."""
    gid = (await state.get_data()).get("group_id")
    if gid is None or not await app.perms.is_admin(gid, message.from_user.id, fresh=True):
        await state.clear()
        await app.gw.send_message(message.chat.id, texts.NOT_ADMIN)
        return None
    return gid


async def _back_to_panel(message: Message, app: AppContext, gid: int, note: str) -> None:
    group = await app.repo.get_group(gid)
    resources = await app.repo.list_resources(gid)
    await app.gw.send_message(message.chat.id, note + texts.panel(group, resources), keyboards.panel(group))


@router.message(PanelInput.resource)
async def input_resource(message: Message, app: AppContext, state: FSMContext, bot) -> None:
    gid = await _target_group(message, app, state)
    if gid is None:
        return
    try:
        ident = parse_identifier(message)
        res = await resolve(bot, app.gw, ident, gid, message.from_user.id)
    except ResourceError as e:
        await app.gw.send_message(message.chat.id, f"<p>⚠️ {texts.esc(e)}</p><footer>Пришлите ещё раз или /cancel.</footer>")
        return
    added = await app.repo.add_resource(gid, res.chat_id, res.kind, res.title, res.url, message.from_user.id)
    await state.clear()
    note = (
        f"<p>✅ Добавлено: <b>{texts.esc(res.title)}</b></p>"
        if added
        else f"<p>ℹ️ <b>{texts.esc(res.title)}</b> уже в списке.</p>"
    )
    log.info("Ресурс %s добавлен в группу %s", res.chat_id, gid)
    await _back_to_panel(message, app, gid, note)


@router.message(PanelInput.trusted)
async def input_trusted(message: Message, app: AppContext, state: FSMContext) -> None:
    gid = await _target_group(message, app, state)
    if gid is None:
        return
    user_id: int | None = None
    origin = message.forward_origin
    if isinstance(origin, MessageOriginUser):
        user_id = origin.sender_user.id
    elif origin is not None:
        await app.gw.send_message(
            message.chat.id,
            "<p>⚠️ Пользователь скрыл аккаунт при пересылке. Пришлите его числовой ID.</p>",
        )
        return
    elif (message.text or "").strip().isdigit():
        user_id = int(message.text.strip())
    if not user_id:
        await app.gw.send_message(message.chat.id, "<p>⚠️ Нужен числовой ID или пересланное сообщение.</p>")
        return
    added = await app.repo.add_trusted(gid, user_id, message.from_user.id)
    await state.clear()
    note = f"<p>✅ Пользователь <code>{user_id}</code> добавлен в доверенные.</p>" if added else (
        f"<p>ℹ️ <code>{user_id}</code> уже доверенный.</p>"
    )
    await _back_to_panel(message, app, gid, note)


def _two_ints(text: str | None) -> tuple[int, int] | None:
    parts = (text or "").replace(",", " ").split()
    if len(parts) != 2 or not all(p.isdigit() for p in parts):
        return None
    return int(parts[0]), int(parts[1])


@router.message(PanelInput.captcha)
async def input_captcha(message: Message, app: AppContext, state: FSMContext) -> None:
    gid = await _target_group(message, app, state)
    if gid is None:
        return
    values = _two_ints(message.text)
    group = await app.repo.get_group(gid)
    if not values or not (3 <= values[0] <= 50 and 3 <= values[1] <= 120):
        await app.gw.send_message(message.chat.id, texts.ask_captcha(group))
        return
    messages, seconds = values
    if messages >= group.mute_threshold:
        await app.gw.send_message(
            message.chat.id,
            f"<p>⚠️ Порог CAPTCHA должен быть меньше порога мута ({group.mute_threshold}).</p>"
            "<footer>Сначала увеличьте порог мута или укажите меньшее число.</footer>",
        )
        return
    await app.repo.update_group(gid, captcha_threshold=messages, flood_window=seconds)
    await state.clear()
    await _back_to_panel(message, app, gid, "<p>✅ Порог CAPTCHA обновлён.</p>")


@router.message(PanelInput.mute)
async def input_mute(message: Message, app: AppContext, state: FSMContext) -> None:
    gid = await _target_group(message, app, state)
    if gid is None:
        return
    values = _two_ints(message.text)
    group = await app.repo.get_group(gid)
    # Telegram: мут короче 30 с или длиннее 366 дней становится вечным,
    # поэтому держим 1 минуту – 30 дней.
    if not values or not (group.captcha_threshold < values[0] <= 100 and 1 <= values[1] <= 43200):
        await app.gw.send_message(message.chat.id, texts.ask_mute(group))
        return
    await app.repo.update_group(gid, mute_threshold=values[0], mute_minutes=values[1])
    await state.clear()
    await _back_to_panel(message, app, gid, "<p>✅ Настройки мута обновлены.</p>")
