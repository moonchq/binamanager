"""Личные сообщения: главное меню (кнопки под полем ввода), выбор групп,
каналов и пользователей встроенными окнами Telegram, ввод значений, справка.

Вместо кнопок можно писать слова («группы», «статус», «помощь», «отмена»)
или команды /setup /status /help /cancel. Сообщения человека бот не
удаляет; короткие служебные ответы бота исчезают сами (см. services/tidy.py)."""

from __future__ import annotations

import logging

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, MessageOriginUser

from .. import emoji as ce
from .. import help_docs
from .. import keyboards as kb
from .. import texts
from ..context import AppContext
from ..services.captcha import Issue
from ..services.permissions import missing_group_rights
from ..services.resources import ResourceError, parse_identifier, resolve
from ..services.moderation import parse as parse_command
from .common import admin_groups, can_configure, connect_group, is_developer, is_group_owner, menu, render_status

log = logging.getLogger(__name__)
router = Router(name="private")
router.message.filter(F.chat.type == "private")


class PanelInput(StatesGroup):
    resource = State()
    trusted = State()
    captcha = State()
    mute = State()
    journal = State()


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


PICKER_STATES = {PanelInput.resource.state, PanelInput.trusted.state, PanelInput.journal.state}


async def _back_to_panel(message: Message, app: AppContext, state: FSMContext, gid: int, note: str) -> None:
    """Короткое подтверждение и свежая панель. После выбора канала или
    пользователя подтверждение возвращает главное меню вместо кнопок выбора."""
    picker = await state.get_state() in PICKER_STATES
    await state.clear()
    if picker:
        await app.tidy.anchor(message.chat.id, note, menu(app, message.chat.id))
    else:
        await app.tidy.transient(message.chat.id, note)
    await send_panel(app, message.chat.id, gid)


# ---------- /start ----------
@router.message(CommandStart())
async def start(message: Message, command: CommandObject, app: AppContext, state: FSMContext) -> None:
    await state.clear()
    user_id = message.from_user.id
    await app.repo.mark_started(user_id, message.from_user.full_name, message.from_user.username)
    payload = command.args or ""

    if (gid := _group_id_from(payload, "cap_")) is not None:
        await _start_captcha(app, gid, user_id)
        return
    if payload == "setup":
        await my_groups(message, app, state)
        return
    if payload == "help":
        await help_cmd(message, app, state)
        return
    if (gid := _group_id_from(payload, "a_")) is not None:
        # /a в группе ведёт сюда: панель только для тех, кто может настраивать.
        if await can_configure(app, gid, user_id):
            await send_panel(app, user_id, gid)
        else:
            await app.tidy.anchor(user_id, texts.NOT_SETTINGS, menu(app, user_id))
        return

    # Приветствие всегда приходит с главным меню под полем ввода.
    group_ids = [gid] if (gid := _group_id_from(payload, "sub_")) is not None else []
    if not group_ids:
        await _welcome(app, user_id)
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
        await _welcome(app, user_id)


async def _welcome(app: AppContext, user_id: int) -> None:
    """Приветствие с главным меню — постоянное сообщение; прежние
    служебные строки больше не нужны."""
    await app.gw.send_message(user_id, texts.welcome_generic(app.bot_username), menu(app, user_id))
    await app.tidy.reset(user_id)


async def _start_captcha(app: AppContext, group_id: int, user_id: int) -> None:
    group = await app.repo.get_group(group_id)
    if group is None or await app.repo.get_flood_state(group_id, user_id) != "suspicious":
        await app.tidy.anchor(user_id, texts.CAPTCHA_NOT_NEEDED, menu(app, user_id))
        return
    result = await app.captcha.issue(group_id, user_id, group.title, force=True)
    if result is Issue.LIMIT:
        await app.gw.send_message(user_id, texts.CAPTCHA_LIMIT)


# ---------- главное меню (кнопки и команды) ----------
@router.message(F.text.func(kb.menu_text(kb.BTN_CANCEL)))
@router.message(Command("cancel"))
async def cancel(message: Message, app: AppContext, state: FSMContext) -> None:
    picker = await state.get_state() in PICKER_STATES
    await state.clear()
    if picker:
        # Вместо кнопок выбора — снова главное меню.
        await app.tidy.anchor(message.chat.id, texts.CANCELLED, menu(app, message.chat.id))
    else:
        await app.tidy.transient(message.chat.id, texts.CANCELLED)


@router.message(F.text.func(kb.menu_text(kb.BTN_HELP)))
@router.message(Command("help", "помощь"), F.text.func(lambda t: len(t.split()) == 1))
async def help_cmd(message: Message, app: AppContext, state: FSMContext) -> None:
    await state.clear()
    await app.gw.send_message(
        message.chat.id, texts.help_private(app.bot_username, app.help_url), kb.help_links(app.help_url, app.bot_username)
    )


@router.callback_query(F.data == "home:show")
async def home_button(cb, app: AppContext, state: FSMContext) -> None:
    if cb.message is None or cb.message.chat.type != "private":
        await cb.answer()
        return
    await state.clear()
    chat_id = cb.message.chat.id
    # Reply-клавиатуру нельзя прикрепить к editMessageText (Telegram разрешает
    # только inline). Убираем старое inline-сообщение и присылаем новое с меню.
    try:
        await app.gw.delete_message(chat_id, cb.message.message_id)
    except Exception:  # noqa: BLE001
        pass
    await app.gw.send_message(chat_id, texts.welcome_generic(app.bot_username), menu(app, cb.from_user.id))
    await cb.answer()


@router.message(Command("buy"))
@router.message(F.text.func(kb.menu_text(kb.BTN_BUY)))
async def buy_luna(message: Message, app: AppContext, state: FSMContext) -> None:
    await state.clear()
    await app.repo.mark_started(
        message.from_user.id, message.from_user.full_name, message.from_user.username
    )
    await app.gw.send_message(
        message.chat.id, texts.luna_home(await app.repo.luna_balance(message.from_user.id)), kb.luna_menu()
    )


# ---------- поиск по справке: «помощь мут», «/help бан», «?реклама» ----------
_SEARCH_PREFIXES = ("/help ", "помощь ", "справка ", "поиск ", "найти ", "?")


def _search_query(text: str | None) -> str | None:
    low = (text or "").strip().lower()
    for prefix in _SEARCH_PREFIXES:
        if low.startswith(prefix) and len(low) > len(prefix):
            return text.strip()[len(prefix):].strip()
    return None


def _hint_query(text: str | None) -> str | None:
    """«мут?», «/ban?», «варн ?» — подсказка по команде (ключ раздела справки)."""
    if not text or "?" not in text or len(text) > 40:
        return None
    cmd = parse_command(text, "")
    if cmd is None or not cmd.hint:
        return None
    section = help_docs.BY_ACTION.get(cmd.action)
    return section.key if section else None


@router.message(F.text.func(_hint_query))
async def command_hint(message: Message, app: AppContext) -> None:
    section = help_docs.BY_KEY[_hint_query(message.text)]
    await app.gw.send_message(
        message.chat.id, texts.help_section(section), kb.help_links(app.help_url, app.bot_username)
    )


@router.message(F.text.func(_search_query))
async def help_search(message: Message, app: AppContext) -> None:
    query = _search_query(message.text) or ""
    found = help_docs.search(query)
    await app.gw.send_message(
        message.chat.id, texts.help_results(query, found), kb.help_links(app.help_url, app.bot_username)
    )


@router.message(F.text.func(kb.menu_text(kb.BTN_GROUPS)))
@router.message(Command("setup"))
async def my_groups(message: Message, app: AppContext, state: FSMContext) -> None:
    await state.clear()
    await app.repo.mark_started(
        message.from_user.id, message.from_user.full_name, message.from_user.username
    )
    groups = await admin_groups(app, message.from_user.id)
    if is_developer(app, message.from_user.id) and len(groups) < len(await app.repo.list_groups()):
        # Владелец бота — обычный участник: в части групп у него нет ранга для настроек.
        await app.gw.send_message(message.chat.id, texts.SELF_SETUP_HINT)
    if not groups:
        await app.tidy.anchor(message.chat.id, texts.NO_GROUPS, menu(app, message.chat.id))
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
        await app.tidy.anchor(message.chat.id, texts.NO_GROUPS, menu(app, message.chat.id))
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
            await app.tidy.transient(message.chat.id, texts.error("Бот не попал в группу. Попробуйте ещё раз."))
            return
        if not await app.perms.is_admin(gid, user_id, fresh=True):
            await app.tidy.transient(message.chat.id, texts.NOT_ADMIN)
            return
        if await app.repo.get_group(gid) is None and not await is_group_owner(app, gid, user_id):
            await app.gw.send_message(message.chat.id, texts.CONNECT_ASKED_OWNER)
            return
        group = await connect_group(app, gid, shared.title or str(gid), user_id, message.from_user.full_name)
        need = missing_group_rights(rights)
        note = texts.setup_done(group, need, in_group=False)
        log.info("Группа %s подключена через выбор чата (%s)", gid, user_id)
        # Если не хватает прав — сообщение остаётся, иначе исчезает само.
        if need:
            await app.gw.send_message(message.chat.id, note)
        else:
            await app.tidy.transient(message.chat.id, note)
        if await can_configure(app, gid, user_id):
            await send_panel(app, message.chat.id, gid)
        else:
            await app.gw.send_message(message.chat.id, texts.NOT_SETTINGS)
        return

    if shared.request_id in (kb.REQ_LOG_CHANNEL, kb.REQ_LOG_GROUP):
        if await state.get_state() != PanelInput.journal.state:
            await app.tidy.transient(message.chat.id, texts.NOT_IN_INPUT)
            return
        await _set_journal(message, app, state, shared.chat_id)
        return

    if shared.request_id in (kb.REQ_RES_CHANNEL, kb.REQ_RES_GROUP):
        if await state.get_state() != PanelInput.resource.state:
            await app.tidy.transient(message.chat.id, texts.NOT_IN_INPUT)
            return
        await _add_resource(message, app, state, bot, shared.chat_id)


@router.message(F.users_shared)
async def users_shared(message: Message, app: AppContext, state: FSMContext) -> None:
    if await state.get_state() != PanelInput.trusted.state:
        await app.tidy.transient(message.chat.id, texts.NOT_IN_INPUT)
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
    """ID группы из состояния, если пользователю всё ещё доступны её настройки."""
    gid = (await state.get_data()).get("group_id")
    if gid is None or not await can_configure(app, gid, message.from_user.id):
        picker = await state.get_state() in PICKER_STATES
        await state.clear()
        if picker:
            await app.tidy.anchor(message.chat.id, texts.NOT_SETTINGS, menu(app, message.chat.id))
        else:
            await app.tidy.transient(message.chat.id, texts.NOT_SETTINGS)
        return None
    return gid


async def _set_journal(message: Message, app: AppContext, state: FSMContext, log_chat_id: int) -> None:
    gid = await _target_group(message, app, state)
    if gid is None:
        return
    group = await app.repo.get_group(gid)
    # Пробная запись: заодно проверяем, что бот может писать в этот чат.
    if await app.gw.send_message(log_chat_id, texts.journal_test(group.title)) is None:
        await app.tidy.transient(message.chat.id, texts.error(texts.JOURNAL_FAILED), delay=8)
        return
    await app.repo.update_group(gid, log_chat_id=log_chat_id)
    log.info("Журнал группы %s -> %s", gid, log_chat_id)
    await _back_to_panel(message, app, state, gid, texts.JOURNAL_SET)


async def _add_resource(message: Message, app: AppContext, state: FSMContext, bot: Bot, ident: int | str) -> None:
    gid = await _target_group(message, app, state)
    if gid is None:
        return
    try:
        res = await resolve(bot, app.gw, ident, gid, message.from_user.id)
    except ResourceError as e:
        await app.tidy.transient(message.chat.id, texts.error(str(e)), delay=8)
        return
    added = await app.repo.add_resource(gid, res.chat_id, res.kind, res.title, res.url, message.from_user.id)
    log.info("Ресурс %s добавлен в группу %s", res.chat_id, gid)
    await _back_to_panel(message, app, state, gid, texts.added_resource(res.title, existed=added is None))


@router.message(PanelInput.resource)
async def input_resource(message: Message, app: AppContext, state: FSMContext, bot: Bot) -> None:
    try:
        ident = parse_identifier(message)
    except ResourceError as e:
        await app.tidy.transient(message.chat.id, texts.error(str(e)), delay=8)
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
        await app.tidy.transient(
            message.chat.id,
            texts.error("Пользователь скрыл аккаунт при пересылке. Выберите его кнопкой или пришлите ID."),
            delay=8,
        )
        return
    elif (message.text or "").strip().isdigit():
        user_id = int(message.text.strip())
    if not user_id:
        await app.tidy.transient(message.chat.id, texts.PICK_TRUSTED, delay=8)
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
    problem = validate_captcha(group, *values) if values else "Пришлите два числа: сообщений и секунд."
    if problem:
        await app.tidy.transient(message.chat.id, texts.error(problem), delay=8)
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
    problem = validate_mute(group, *values) if values else "Пришлите два числа: сообщений и минут."
    if problem:
        await app.tidy.transient(message.chat.id, texts.error(problem), delay=8)
        return
    await app.repo.update_group(gid, mute_threshold=values[0], mute_minutes=values[1])
    await _back_to_panel(message, app, state, gid, f"{ce.BADGE} Настройки мута обновлены.")
