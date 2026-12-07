"""Личные сообщения: главное меню (кнопки под полем ввода), выбор групп,
каналов и пользователей встроенными окнами Telegram, ввод значений.
Команды /start /setup /status /help /cancel тоже работают."""

from __future__ import annotations

import logging

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, MessageOriginUser

from .. import emoji as ce
from .. import keyboards as kb
from .. import texts
from ..context import AppContext
from ..services.captcha import Issue
from ..services.permissions import missing_group_rights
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


async def send_panel(app: AppContext, chat_id: int, gid: int) -> None:
    group = await app.repo.get_group(gid)
    resources = await app.repo.list_resources(gid)
    await app.gw.send_message(chat_id, texts.panel(group, resources), kb.panel(group))


async def _back_to_panel(message: Message, app: AppContext, state: FSMContext, gid: int, note: str) -> None:
    """Короткое подтверждение (возвращает главное меню) и свежая панель."""
    await state.clear()
    await app.gw.send_message(message.chat.id, note, kb.main_menu())
    await send_panel(app, message.chat.id, gid)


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
        await my_groups(message, app, state)
        return

    # Приветствие всегда приходит с главным меню под полем ввода.
    group_ids = [gid] if (gid := _group_id_from(payload, "sub_")) is not None else []
    if not group_ids:
        await app.gw.send_message(user_id, texts.welcome_generic(app.bot_username), kb.main_menu())
        # Правила групп, где пользователя уже не пустило.
        group_ids = await app.repo.blocked_groups_for_user(user_id, limit=3)
    shown = False
    for gid in group_ids:
        group = await app.repo.get_group(gid)
        if group is None:
            continue
        resources = await app.repo.list_resources(gid)
        await app.gw.send_message(user_id, texts.welcome_group(group, resources))
        shown = True
    if payload.startswith("sub_") and not shown:
        await app.gw.send_message(user_id, texts.welcome_generic(app.bot_username), kb.main_menu())


async def _start_captcha(app: AppContext, group_id: int, user_id: int) -> None:
    group = await app.repo.get_group(group_id)
    if group is None or await app.repo.get_flood_state(group_id, user_id) != "suspicious":
        await app.gw.send_message(user_id, texts.CAPTCHA_NOT_NEEDED, kb.main_menu())
        return
    result = await app.captcha.issue(group_id, user_id, group.title, force=True)
    if result is Issue.LIMIT:
        await app.gw.send_message(user_id, texts.CAPTCHA_LIMIT)


# ---------- главное меню (кнопки и команды) ----------
@router.message(F.text.func(kb.menu_text(kb.BTN_CANCEL)))
@router.message(Command("cancel"))
async def cancel(message: Message, app: AppContext, state: FSMContext) -> None:
    await state.clear()
    await app.gw.send_message(message.chat.id, texts.CANCELLED, kb.main_menu())


@router.message(F.text.func(kb.menu_text(kb.BTN_HELP)))
@router.message(Command("help"))
async def help_cmd(message: Message, app: AppContext, state: FSMContext) -> None:
    await state.clear()
    await app.gw.send_message(message.chat.id, texts.help_private(app.bot_username))


@router.message(F.text.func(kb.menu_text(kb.BTN_GROUPS)))
@router.message(Command("setup"))
async def my_groups(message: Message, app: AppContext, state: FSMContext) -> None:
    await state.clear()
    await app.repo.mark_started(message.from_user.id)
    groups = await admin_groups(app, message.from_user.id)
    if not groups:
        await app.gw.send_message(message.chat.id, texts.NO_GROUPS, kb.main_menu())
        return
    if len(groups) == 1:
        await send_panel(app, message.chat.id, groups[0].chat_id)
        return
    await app.gw.send_message(message.chat.id, texts.choose_group(), kb.groups(groups))


@router.message(F.text.func(kb.menu_text(kb.BTN_STATUS)))
@router.message(Command("status"))
async def status(message: Message, app: AppContext, state: FSMContext) -> None:
    await state.clear()
    groups = await admin_groups(app, message.from_user.id)
    if not groups:
        await app.gw.send_message(message.chat.id, texts.NO_GROUPS, kb.main_menu())
        return
    for group in groups[:5]:
        await app.gw.send_message(message.chat.id, await render_status(app, group), kb.back(group.chat_id))


# ---------- выбор чата встроенным окном Telegram ----------
@router.message(F.chat_shared)
async def chat_shared(message: Message, app: AppContext, state: FSMContext, bot: Bot) -> None:
    shared = message.chat_shared
    user_id = message.from_user.id

    if shared.request_id == kb.REQ_CONNECT_GROUP:
        await state.clear()
        gid = shared.chat_id
        rights = await app.perms.bot_rights(gid)
        if rights is None or rights.status in ("left", "kicked"):
            await app.gw.send_message(
                message.chat.id, texts.error("Бот не попал в группу. Попробуйте ещё раз."), kb.main_menu()
            )
            return
        if not await app.perms.is_admin(gid, user_id, fresh=True):
            await app.gw.send_message(message.chat.id, texts.NOT_ADMIN, kb.main_menu())
            return
        group = await app.repo.register_group(gid, shared.title or str(gid))
        need = missing_group_rights(rights)
        note = texts.setup_done(group, need, in_group=False)
        log.info("Группа %s подключена через выбор чата (%s)", gid, user_id)
        await app.gw.send_message(message.chat.id, note, kb.main_menu())
        await send_panel(app, message.chat.id, gid)
        return

    if shared.request_id in (kb.REQ_RES_CHANNEL, kb.REQ_RES_GROUP):
        if await state.get_state() != PanelInput.resource.state:
            await app.gw.send_message(message.chat.id, texts.NOT_IN_INPUT, kb.main_menu())
            return
        await _add_resource(message, app, state, bot, shared.chat_id)


@router.message(F.users_shared)
async def users_shared(message: Message, app: AppContext, state: FSMContext) -> None:
    if await state.get_state() != PanelInput.trusted.state:
        await app.gw.send_message(message.chat.id, texts.NOT_IN_INPUT, kb.main_menu())
        return
    gid = await _target_group(message, app, state)
    if gid is None:
        return
    added = existed = 0
    shared = message.users_shared
    user_ids = [u.user_id for u in shared.users or []] or list(shared.user_ids or [])
    for uid in user_ids:
        if await app.repo.add_trusted(gid, uid, message.from_user.id):
            added += 1
        else:
            existed += 1
    await _back_to_panel(message, app, state, gid, texts.added_trusted(added, existed))


# ---------- ввод значений из панели ----------
async def _target_group(message: Message, app: AppContext, state: FSMContext) -> int | None:
    """ID группы из состояния, если пользователь всё ещё её администратор."""
    gid = (await state.get_data()).get("group_id")
    if gid is None or not await app.perms.is_admin(gid, message.from_user.id, fresh=True):
        await state.clear()
        await app.gw.send_message(message.chat.id, texts.NOT_ADMIN, kb.main_menu())
        return None
    return gid


async def _add_resource(message: Message, app: AppContext, state: FSMContext, bot: Bot, ident: int | str) -> None:
    gid = await _target_group(message, app, state)
    if gid is None:
        return
    try:
        res = await resolve(bot, app.gw, ident, gid, message.from_user.id)
    except ResourceError as e:
        await app.gw.send_message(message.chat.id, texts.error(str(e)), kb.pick_resource())
        return
    added = await app.repo.add_resource(gid, res.chat_id, res.kind, res.title, res.url, message.from_user.id)
    log.info("Ресурс %s добавлен в группу %s", res.chat_id, gid)
    await _back_to_panel(message, app, state, gid, texts.added_resource(res.title, existed=added is None))


@router.message(PanelInput.resource)
async def input_resource(message: Message, app: AppContext, state: FSMContext, bot: Bot) -> None:
    try:
        ident = parse_identifier(message)
    except ResourceError as e:
        await app.gw.send_message(message.chat.id, texts.error(str(e)), kb.pick_resource())
        return
    await _add_resource(message, app, state, bot, ident)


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
            texts.error("Пользователь скрыл аккаунт при пересылке. Выберите его кнопкой или пришлите ID."),
            kb.pick_trusted(),
        )
        return
    elif (message.text or "").strip().isdigit():
        user_id = int(message.text.strip())
    if not user_id:
        await app.gw.send_message(message.chat.id, texts.PICK_TRUSTED, kb.pick_trusted())
        return
    added = await app.repo.add_trusted(gid, user_id, message.from_user.id)
    await _back_to_panel(message, app, state, gid, texts.added_trusted(int(added), int(not added)))


def _two_ints(text: str | None) -> tuple[int, int] | None:
    parts = (text or "").replace(",", " ").split()
    if len(parts) != 2 or not all(p.isdigit() for p in parts):
        return None
    return int(parts[0]), int(parts[1])


def validate_captcha(group, messages: int, seconds: int) -> str | None:
    if not (3 <= messages <= 50 and 3 <= seconds <= 120):
        return "Допустимо: 3–50 сообщений и 3–120 секунд."
    if messages >= group.mute_threshold:
        return f"Порог CAPTCHA должен быть меньше порога мута ({group.mute_threshold})."
    return None


def validate_mute(group, messages: int, minutes: int) -> str | None:
    # Telegram: мут короче 30 с или длиннее 366 дней становится вечным,
    # поэтому держим 1 минуту – 30 дней.
    if not (group.captcha_threshold < messages <= 100):
        return f"Порог мута должен быть больше порога CAPTCHA ({group.captcha_threshold}) и не больше 100."
    if not (1 <= minutes <= 43200):
        return "Длительность мута: 1–43200 минут."
    return None


@router.message(PanelInput.captcha)
async def input_captcha(message: Message, app: AppContext, state: FSMContext) -> None:
    gid = await _target_group(message, app, state)
    if gid is None:
        return
    group = await app.repo.get_group(gid)
    values = _two_ints(message.text)
    problem = validate_captcha(group, *values) if values else "Пришлите два числа, например: 8 10"
    if problem:
        await app.gw.send_message(message.chat.id, texts.error(problem), kb.cancel_only())
        return
    await app.repo.update_group(gid, captcha_threshold=values[0], flood_window=values[1])
    await _back_to_panel(message, app, state, gid, f"{ce.BADGE} Порог CAPTCHA обновлён.")


@router.message(PanelInput.mute)
async def input_mute(message: Message, app: AppContext, state: FSMContext) -> None:
    gid = await _target_group(message, app, state)
    if gid is None:
        return
    group = await app.repo.get_group(gid)
    values = _two_ints(message.text)
    problem = validate_mute(group, *values) if values else "Пришлите два числа, например: 14 30"
    if problem:
        await app.gw.send_message(message.chat.id, texts.error(problem), kb.cancel_only())
        return
    await app.repo.update_group(gid, mute_threshold=values[0], mute_minutes=values[1])
    await _back_to_panel(message, app, state, gid, f"{ce.BADGE} Настройки мута обновлены.")
