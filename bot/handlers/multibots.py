"""Мультиботы: создание и управление персональными ботами.

Поток создания: «Создать бота» → ссылка на @BotFather → отдельная кнопка
«Добавить созданного бота» → токен (удаляется из чата) → getMe → подтверждение
→ оплата 310 Luna → сохранение в зашифрованном виде → запуск.

Панель владельца: список с поиском и пагинацией, статусы рантайма, персональная
панель бота (группы, настройки, команды, профиль, статистика, журнал ошибок),
смена токена, включение/выключение и удаление. Все действия ограничены owner_id;
токены не пишутся в логи, сообщения и callback_data.
"""

from __future__ import annotations

import logging
import re
import secrets
import time

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from .. import keyboards as kb
from .. import texts
from ..commands import PRIVATE_BOT_COMMANDS
from ..context import AppContext
from ..services import botmanager
from ..services.botmanager import BOT_PRICE, is_main_bot_token, validate_token

log = logging.getLogger(__name__)
router = Router(name="multibots")

PAGE_SIZE = 5
_TOKENISH = re.compile(r"\d{5,}:[A-Za-z0-9_-]{10,}")


class BotFlow(StatesGroup):
    token = State()
    confirm = State()
    search = State()
    retoken = State()
    retoken_confirm = State()


def _private(cb: CallbackQuery) -> bool:
    return cb.message is not None and cb.message.chat.type == "private"


async def _authorized(cb: CallbackQuery, app: AppContext) -> bool:
    if not _private(cb):
        await cb.answer(texts.MB_PRIVATE_ONLY, show_alert=True)
        return False
    return True


async def _edit(cb: CallbackQuery, app: AppContext, text: str, markup) -> None:
    if cb.message is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    await app.gw.edit_message(cb.message.chat.id, cb.message.message_id, text, markup)


def _int_part(cb: CallbackQuery, index: int) -> int | None:
    try:
        return int((cb.data or "").split(":")[index])
    except (IndexError, ValueError):
        return None


async def _owned_bot(cb: CallbackQuery, app: AppContext):
    bot_id = _int_part(cb, 2)
    if bot_id is None:
        await cb.answer(texts.MB_NOT_FOUND, show_alert=True)
        return None
    bot = await app.repo.get_personal_bot(bot_id)
    if bot is None or bot.owner_id != cb.from_user.id:
        await cb.answer(texts.MB_NOT_FOUND, show_alert=True)
        return None
    return bot


async def _bots_page(app: AppContext, owner_id: int, query: str | None = None, page: int = 0):
    bots = await app.repo.list_personal_bots(owner_id)
    if query:
        needle = query.strip().lower()
        bots = [
            b
            for b in bots
            if needle in (b.bot_username or "").lower()
            or needle in (b.bot_name or "").lower()
            or needle == str(b.id)
            or needle == str(b.telegram_bot_id)
        ]
    bots = sorted(bots, key=lambda b: b.id)
    total = len(bots)
    pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    page = max(0, min(page, pages - 1))
    items = bots[page * PAGE_SIZE : (page + 1) * PAGE_SIZE]
    counts = {b.id: await app.repo.count_bot_groups(b.id) for b in items}
    return items, counts, page, pages, total


async def _home_data(app: AppContext, owner_id: int, query: str | None = None, page: int = 0):
    items, counts, page, pages, total = await _bots_page(app, owner_id, query, page)
    balance = await app.repo.luna_balance(owner_id)
    text = texts.my_bots(balance, items, BOT_PRICE, counts, query=query, page=page, pages=pages, total=total)
    markup = kb.bots_list_kb(items, page, pages, query)
    return text, markup


async def _render_home(
    cb: CallbackQuery, app: AppContext, state: FSMContext | None = None, query: str | None = None, page: int = 0
) -> None:
    data = await state.get_data() if state is not None else {}
    if query is None:
        query = data.get("mb_query")
    text, markup = await _home_data(app, cb.from_user.id, query, page)
    await _edit(cb, app, text, markup)


@router.message(F.chat.type == "private", Command("multibot"))
@router.message(
    F.chat.type == "private",
    F.text.func(lambda text: isinstance(text, str) and text.strip().lower() == kb.BTN_MULTIBOT.lower()),
)
async def open_my_bots(message: Message, app: AppContext, state: FSMContext) -> None:
    if message.from_user is None:
        return
    await state.clear()
    text, markup = await _home_data(app, message.from_user.id)
    await app.gw.send_message(message.chat.id, text, markup)


@router.callback_query(F.data.in_({"mb:home", "mb:list"}))
async def mb_home(cb: CallbackQuery, app: AppContext, state: FSMContext) -> None:
    if not await _authorized(cb, app):
        return
    await state.clear()
    await _render_home(cb, app, state, query="", page=0)
    await cb.answer()


@router.callback_query(F.data.startswith("mb:list:"))
async def mb_list(cb: CallbackQuery, app: AppContext, state: FSMContext) -> None:
    if not await _authorized(cb, app):
        return
    page = _int_part(cb, 2)
    if page is None or page < 0:
        await cb.answer(texts.MB_BAD_PAGE, show_alert=True)
        return
    await _render_home(cb, app, state, page=page)
    await cb.answer()


@router.callback_query(F.data == "mb:search")
async def mb_search(cb: CallbackQuery, app: AppContext, state: FSMContext) -> None:
    if not await _authorized(cb, app):
        return
    await state.clear()
    await state.set_state(BotFlow.search)
    await _edit(cb, app, texts.MB_SEARCH_PROMPT, kb.bot_cancel_kb("mb:home"))
    await cb.answer()


@router.message(StateFilter(BotFlow.search), F.chat.type == "private")
async def mb_search_input(message: Message, app: AppContext, state: FSMContext) -> None:
    if message.from_user is None:
        return
    text = (message.text or "").strip()
    if text and _TOKENISH.search(text):
        try:
            await app.gw.delete_message(message.chat.id, message.message_id)
        except Exception as exc:  # noqa: BLE001
            log.warning("event=secondary_operation_failed error_code=%s", type(exc).__name__)
        await state.clear()
        await app.tidy.transient(message.chat.id, texts.MB_SEARCH_TOKEN_BLOCKED)
        return
    if not text or text.startswith("/"):
        await state.clear()
        await app.tidy.transient(message.chat.id, texts.MB_SEARCH_CANCELLED)
        received, markup = await _home_data(app, message.from_user.id)
        await app.gw.send_message(message.chat.id, received, markup)
        return
    if len(text) > 64:
        await app.tidy.transient(message.chat.id, texts.MB_SEARCH_TOO_LONG)
        return
    await state.clear()
    await state.update_data(mb_query=text)
    received, markup = await _home_data(app, message.from_user.id, query=text, page=0)
    await app.gw.send_message(message.chat.id, received, markup)


@router.callback_query(F.data == "mb:new")
async def mb_new(cb: CallbackQuery, app: AppContext, state: FSMContext) -> None:
    if not await _authorized(cb, app):
        return
    await state.clear()
    balance = await app.repo.luna_balance(cb.from_user.id)
    await _edit(cb, app, texts.bot_create_instruction(BOT_PRICE, balance), kb.bot_new_kb())
    await cb.answer()


@router.callback_query(F.data == "mb:add")
async def mb_add(cb: CallbackQuery, app: AppContext, state: FSMContext) -> None:
    if not await _authorized(cb, app):
        return
    await state.clear()
    uid = cb.from_user.id
    balance = await app.repo.luna_balance(uid)
    if balance < BOT_PRICE:
        await cb.answer(texts.mb_need_balance(BOT_PRICE, balance), show_alert=True)
        return
    await state.set_state(BotFlow.token)
    await _edit(cb, app, texts.bot_token_wait(), kb.bot_cancel_kb("mb:home"))
    await cb.answer()


@router.message(StateFilter(BotFlow.token), F.chat.type == "private")
async def mb_token(message: Message, app: AppContext, state: FSMContext) -> None:
    if message.from_user is None or message.chat.type != "private":
        await state.clear()
        return
    token = (message.text or "").strip()
    if token.startswith(("/", "!", ".")):
        await state.clear()
        text, markup = await _home_data(app, message.from_user.id)
        await app.gw.send_message(message.chat.id, texts.MB_CREATION_CANCELLED + "\n\n" + text, markup)
        return
    if not token:
        await app.tidy.transient(message.chat.id, texts.MB_TOKEN_SEND_PROMPT)
        return
    # Сообщение с токеном — служебное: удаляем, чтобы не осталось в истории.
    try:
        removed = await app.gw.delete_message(message.chat.id, message.message_id)
    except (TelegramAPIError, OSError, RuntimeError, ValueError):
        removed = False
    if not removed:
        await app.gw.send_message(message.chat.id, "Не удалось удалить токен. Удалите сообщение вручную.")
    status = await app.gw.send_message(message.chat.id, texts.bot_token_checking())
    if app.cipher is None:
        app.tidy.junk(message.chat.id, status)
        await app.gw.send_message(
            message.chat.id,
            texts.bot_token_invalid(texts.MB_NO_CIPHER),
            kb.bot_cancel_kb("mb:home"),
        )
        return
    info, error = await validate_token(token)
    if info is None:
        app.tidy.junk(message.chat.id, status)
        await app.gw.send_message(message.chat.id, texts.bot_token_invalid(error), kb.bot_cancel_kb("mb:home"))
        return
    if is_main_bot_token(app, info.id):
        app.tidy.junk(message.chat.id, status)
        await app.gw.send_message(
            message.chat.id,
            texts.bot_token_invalid(texts.MB_TOKEN_MAIN_CREATE),
            kb.bot_cancel_kb("mb:home"),
        )
        return
    existing = await app.repo.get_personal_bot_by_token_hash(app.cipher.fingerprint(token))
    if existing is None:
        existing = await app.repo.get_personal_bot_by_telegram_id(info.id)
    if existing is not None:
        app.tidy.junk(message.chat.id, status)
        await app.gw.send_message(
            message.chat.id,
            texts.bot_token_invalid(texts.MB_TOKEN_EXISTS),
            kb.bot_cancel_kb("mb:home"),
        )
        return
    balance = await app.repo.luna_balance(message.from_user.id)
    await state.set_state(BotFlow.confirm)
    nonce = secrets.token_urlsafe(9)
    await state.update_data(
        nonce=nonce,
        expires=time.monotonic() + 600,
        token=app.cipher.encrypt(token),
        info_id=info.id,
        info_username=info.username,
        info_name=info.name,
    )
    app.tidy.junk(message.chat.id, status)
    await app.gw.send_message(
        message.chat.id, texts.bot_confirm(info, BOT_PRICE, balance), kb.bot_confirm_kb(nonce, BOT_PRICE)
    )


@router.callback_query(F.data.regexp(r"^mb:create(:|$)"))
async def mb_create(cb: CallbackQuery, app: AppContext, state: FSMContext) -> None:
    if app.cipher is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    if not await _authorized(cb, app):
        return
    data = await state.get_data()
    if not data.get("nonce") or cb.data != f"mb:create:{data['nonce']}":
        await cb.answer("Подтверждение устарело. Откройте последний экран.", show_alert=True)
        return
    if data.get("expires", 0) < time.monotonic():
        await state.clear()
        await cb.answer("Время истекло. Отправьте токен заново через Мультибот.", show_alert=True)
        return
    token = data.get("token") if await state.get_state() == BotFlow.confirm.state else None
    if not token:
        await cb.answer(texts.MB_TOKEN_MISSING_CREATE, show_alert=True)
        await state.clear()
        await _render_home(cb, app, state, query="", page=0)
        return
    await cb.answer(texts.MB_CREATE_CHECKING)
    result = await botmanager.create_personal_bot(app, cb.from_user.id, app.cipher.decrypt(token))
    # Токен больше не нужен в состоянии.
    await state.clear()
    balance = await app.repo.luna_balance(cb.from_user.id)
    if result.ok and result.info is not None:
        await _edit(cb, app, texts.bot_created(result.info, balance, BOT_PRICE), kb.bot_created_kb(result.bot_id))
        return
    text = texts.bot_create_error(result.error, balance)
    if result.insufficient:
        text += "\n" + texts.MB_INSUFFICIENT_HINT
    await _edit(cb, app, text, kb.bot_cancel_kb("mb:home"))


@router.callback_query(F.data == "mb:cancel")
async def mb_cancel(cb: CallbackQuery, app: AppContext, state: FSMContext) -> None:
    if not await _authorized(cb, app):
        return
    await state.clear()
    await _render_home(cb, app, state, query="", page=0)
    await cb.answer(texts.MB_CANCEL_ANSWER)


@router.callback_query(F.data.startswith("mb:b:"))
async def mb_bot(cb: CallbackQuery, app: AppContext, state: FSMContext) -> None:
    if not await _authorized(cb, app):
        return
    await state.clear()
    bot = await _owned_bot(cb, app)
    if bot is None:
        return
    groups = await app.repo.count_bot_groups(bot.id)
    await _edit(cb, app, texts.bot_panel(bot, groups, BOT_PRICE), kb.bot_panel_kb(bot))
    await cb.answer()


@router.callback_query(F.data.startswith("mb:set:"))
async def mb_settings(cb: CallbackQuery, app: AppContext, state: FSMContext) -> None:
    if not await _authorized(cb, app):
        return
    await state.clear()
    bot = await _owned_bot(cb, app)
    if bot is None:
        return
    await _edit(cb, app, texts.bot_settings_view(bot), kb.bot_settings_kb(bot))
    await cb.answer()


@router.callback_query(F.data.startswith("mb:t:"))
async def mb_toggle(cb: CallbackQuery, app: AppContext, state: FSMContext) -> None:
    if cb.data is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    if not await _authorized(cb, app):
        return
    bot = await _owned_bot(cb, app)
    if bot is None:
        return
    target = cb.data.split(":")[3:]
    if target not in (["0"], ["1"]) or bot.is_active == (target == ["1"]):
        await _edit(cb, app, texts.bot_settings_view(bot), kb.bot_settings_kb(bot))
        await cb.answer("Проверьте текущее состояние.")
        return
    ok, message = await botmanager.set_bot_active(app, bot.owner_id, bot.id, target == ["1"])
    bot = await app.repo.get_personal_bot(bot.id)
    if bot is None:
        await cb.answer(texts.MB_NOT_FOUND, show_alert=True)
        return
    groups = await app.repo.count_bot_groups(bot.id)
    await _edit(cb, app, texts.bot_panel(bot, groups, BOT_PRICE), kb.bot_panel_kb(bot))
    await cb.answer(message, show_alert=not ok)


@router.callback_query(F.data.startswith("mb:rt:"))
async def mb_retoken(cb: CallbackQuery, app: AppContext, state: FSMContext) -> None:
    if not await _authorized(cb, app):
        return
    await state.clear()
    bot = await _owned_bot(cb, app)
    if bot is None:
        return
    await state.set_state(BotFlow.retoken)
    await state.update_data(retoken_bot_id=bot.id)
    await _edit(cb, app, texts.bot_retoken_wait(bot), kb.bot_cancel_kb(f"mb:set:{bot.id}", "Отмена"))
    await cb.answer()


@router.message(StateFilter(BotFlow.retoken), F.chat.type == "private")
async def mb_retoken_token(message: Message, app: AppContext, state: FSMContext) -> None:
    data = await state.get_data()
    bot_id = data.get("retoken_bot_id")
    bot = await app.repo.get_personal_bot(bot_id) if bot_id is not None else None
    if (
        message.from_user is None
        or message.chat.type != "private"
        or bot is None
        or bot.owner_id != message.from_user.id
    ):
        await state.clear()
        return
    token = (message.text or "").strip()
    if token.startswith(("/", "!", ".")):
        await state.clear()
        groups = await app.repo.count_bot_groups(bot.id)
        await app.gw.send_message(message.chat.id, texts.bot_panel(bot, groups, BOT_PRICE), kb.bot_panel_kb(bot))
        return
    try:
        removed = await app.gw.delete_message(message.chat.id, message.message_id)
    except (TelegramAPIError, OSError, RuntimeError, ValueError):
        removed = False
    if not removed:
        await app.gw.send_message(message.chat.id, "Не удалось удалить токен. Удалите сообщение вручную.")
    if not token:
        await app.tidy.transient(message.chat.id, texts.MB_TOKEN_SEND_PROMPT)
        return
    if app.cipher is None:
        await app.gw.send_message(
            message.chat.id, texts.bot_token_invalid(texts.MB_NO_CIPHER), kb.bot_cancel_kb(f"mb:set:{bot.id}", "Назад")
        )
        return
    status = await app.gw.send_message(message.chat.id, texts.bot_token_checking())
    info, error = await validate_token(token)
    if info is None:
        app.tidy.junk(message.chat.id, status)
        await app.gw.send_message(
            message.chat.id, texts.bot_token_invalid(error), kb.bot_cancel_kb(f"mb:set:{bot.id}", "Назад")
        )
        return
    if is_main_bot_token(app, info.id):
        app.tidy.junk(message.chat.id, status)
        await app.gw.send_message(
            message.chat.id,
            texts.bot_token_invalid(texts.MB_TOKEN_MAIN_RETOKEN),
            kb.bot_cancel_kb(f"mb:set:{bot.id}", "Назад"),
        )
        return
    digest = app.cipher.fingerprint(token)
    duplicate = await app.repo.get_personal_bot_by_token_hash(digest)
    if duplicate is None:
        duplicate = await app.repo.get_personal_bot_by_telegram_id(info.id)
    if duplicate is not None and duplicate.id != bot.id:
        app.tidy.junk(message.chat.id, status)
        await app.gw.send_message(
            message.chat.id,
            texts.bot_token_invalid(texts.MB_TOKEN_OTHER_BOT),
            kb.bot_cancel_kb(f"mb:set:{bot.id}", "Назад"),
        )
        return
    app.tidy.junk(message.chat.id, status)
    await state.set_state(BotFlow.retoken_confirm)
    nonce = secrets.token_urlsafe(9)
    await state.update_data(
        nonce=nonce,
        expires=time.monotonic() + 600,
        retoken_bot_id=bot.id,
        retoken_token=app.cipher.encrypt(token),
        retoken_username=info.username,
        retoken_name=info.name,
        retoken_tg_id=info.id,
    )
    await app.gw.send_message(
        message.chat.id,
        texts.bot_retoken_confirm(bot, info, bool(bot.is_active)),
        kb.bot_retoken_confirm_kb(bot.id, nonce),
    )


@router.callback_query(F.data.startswith("mb:rtc:"))
async def mb_retoken_confirm(cb: CallbackQuery, app: AppContext, state: FSMContext) -> None:
    if app.cipher is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    if not await _authorized(cb, app):
        return
    current = await state.get_state()
    data = await state.get_data()
    bot = await _owned_bot(cb, app)
    if bot is None:
        return
    if not data.get("nonce") or cb.data != f"mb:rtc:{bot.id}:{data['nonce']}":
        await cb.answer("Подтверждение устарело.", show_alert=True)
        return
    token = data.get("retoken_token") if data.get("expires", 0) > time.monotonic() else None
    if current != BotFlow.retoken_confirm.state or not token or data.get("retoken_bot_id") != bot.id:
        await cb.answer(texts.MB_TOKEN_MISSING_RETOKEN, show_alert=True)
        await state.clear()
        await _edit(cb, app, texts.bot_settings_view(bot), kb.bot_settings_kb(bot))
        return
    await cb.answer(texts.MB_RETOKEN_CHECKING)
    ok, message = await botmanager.change_personal_bot_token(app, cb.from_user.id, bot.id, app.cipher.decrypt(token))
    await state.clear()
    bot = await app.repo.get_personal_bot(bot.id)
    if bot is None:
        await _render_home(cb, app, state, query="", page=0)
        return
    if ok:
        groups = await app.repo.count_bot_groups(bot.id)
        await _edit(cb, app, texts.bot_panel(bot, groups, BOT_PRICE), kb.bot_panel_kb(bot))
        await cb.answer(message)
    else:
        await _edit(cb, app, texts.error(message) + "\n\n" + texts.bot_settings_view(bot), kb.bot_settings_kb(bot))
        await cb.answer(message, show_alert=True)


@router.callback_query(F.data.startswith("mb:g:"))
async def mb_groups(cb: CallbackQuery, app: AppContext) -> None:
    if not await _authorized(cb, app):
        return
    bot = await _owned_bot(cb, app)
    if bot is None:
        return
    groups = await app.repo.list_bot_groups(bot.id)
    await _edit(cb, app, texts.bot_groups_view(bot, groups), kb.bot_groups_kb(bot, groups))
    await cb.answer()


@router.callback_query(F.data.startswith("mb:gr:"))
async def mb_group_remove(cb: CallbackQuery, app: AppContext) -> None:
    if cb.data is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    if not await _authorized(cb, app):
        return
    try:
        _, _, bot_s, group_s = cb.data.split(":")
        bot_id, group_id = int(bot_s), int(group_s)
    except ValueError:
        await cb.answer()
        return
    bot = await app.repo.get_personal_bot(bot_id)
    if bot is None or bot.owner_id != cb.from_user.id:
        await cb.answer(texts.MB_NOT_FOUND, show_alert=True)
        return
    removed = await app.repo.remove_bot_group(bot_id, group_id)
    groups = await app.repo.list_bot_groups(bot_id)
    await _edit(cb, app, texts.bot_groups_view(bot, groups), kb.bot_groups_kb(bot, groups))
    await cb.answer(texts.MB_GROUP_REMOVED if removed else texts.MB_GROUP_ALREADY_REMOVED)


@router.callback_query(F.data.startswith("mb:cmds:"))
async def mb_commands(cb: CallbackQuery, app: AppContext) -> None:
    if not await _authorized(cb, app):
        return
    bot = await _owned_bot(cb, app)
    if bot is None:
        return
    await _edit(cb, app, texts.bot_commands_view(bot, PRIVATE_BOT_COMMANDS), kb.bot_commands_kb(bot.id))
    await cb.answer()


@router.callback_query(F.data.startswith("mb:cmdapply:"))
@router.callback_query(F.data.startswith("mb:cmdreset:"))
async def mb_commands_apply(cb: CallbackQuery, app: AppContext) -> None:
    if cb.data is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    if not await _authorized(cb, app):
        return
    bot = await _owned_bot(cb, app)
    if bot is None:
        return
    if app.multibots is None:
        await cb.answer(texts.MB_MANAGER_UNAVAILABLE, show_alert=True)
        return
    reset = cb.data.startswith("mb:cmdreset:")
    ok, message = await app.multibots.apply_commands(bot.id, PRIVATE_BOT_COMMANDS, reset=reset)
    await cb.answer(message, show_alert=not ok)
    bot = await app.repo.get_personal_bot(bot.id) or bot
    await _edit(cb, app, texts.bot_commands_view(bot, PRIVATE_BOT_COMMANDS), kb.bot_commands_kb(bot.id))


@router.callback_query(F.data.startswith("mb:prof:"))
async def mb_profile(cb: CallbackQuery, app: AppContext) -> None:
    if not await _authorized(cb, app):
        return
    bot = await _owned_bot(cb, app)
    if bot is None:
        return
    profile = await app.multibots.get_profile(bot.id) if app.multibots is not None else None
    await _edit(cb, app, texts.bot_profile_view(bot, profile), kb.bot_profile_kb(bot.id))
    await cb.answer()


@router.callback_query(F.data.startswith("mb:profapply:"))
async def mb_profile_apply(cb: CallbackQuery, app: AppContext) -> None:
    if not await _authorized(cb, app):
        return
    bot = await _owned_bot(cb, app)
    if bot is None:
        return
    if app.multibots is None:
        await cb.answer(texts.MB_MANAGER_UNAVAILABLE, show_alert=True)
        return
    description = bot.description or texts.MB_DEFAULT_DESCRIPTION.format(bot.bot_username)
    short = texts.MB_SHORT_DESCRIPTION.format(bot.bot_username)[:120]
    ok, message = await app.multibots.apply_profile(bot.id, bot.bot_name, description, short)
    await cb.answer(message, show_alert=not ok)
    profile = await app.multibots.get_profile(bot.id)
    await _edit(cb, app, texts.bot_profile_view(bot, profile), kb.bot_profile_kb(bot.id))


@router.callback_query(F.data.startswith("mb:stat:"))
async def mb_stats(cb: CallbackQuery, app: AppContext) -> None:
    if not await _authorized(cb, app):
        return
    bot = await _owned_bot(cb, app)
    if bot is None:
        return
    groups = await app.repo.count_bot_groups(bot.id)
    errors = await app.repo.count_bot_errors(bot.id)
    await _edit(cb, app, texts.bot_stats_view(bot, groups, errors), kb.bot_stats_kb(bot.id))
    await cb.answer()


@router.callback_query(F.data.startswith("mb:err:"))
async def mb_errors(cb: CallbackQuery, app: AppContext) -> None:
    if not await _authorized(cb, app):
        return
    bot = await _owned_bot(cb, app)
    if bot is None:
        return
    errors = await app.repo.list_bot_errors(bot.id, limit=10)
    await _edit(cb, app, texts.bot_errors_view(bot, errors), kb.bot_errors_kb(bot.id))
    await cb.answer()


@router.callback_query(F.data.startswith("mb:da:"))
async def mb_delete_ask(cb: CallbackQuery, app: AppContext) -> None:
    if not await _authorized(cb, app):
        return
    bot = await _owned_bot(cb, app)
    if bot is None:
        return
    nonce = secrets.token_urlsafe(9)
    app.confirmations.set(("delete_bot", bot.id, bot.owner_id), nonce, 120)
    await _edit(cb, app, texts.bot_delete_ask(bot), kb.bot_delete_kb(bot.id, nonce))
    await cb.answer()


@router.callback_query(F.data.startswith("mb:d:"))
async def mb_delete(cb: CallbackQuery, app: AppContext, state: FSMContext) -> None:
    if not await _authorized(cb, app):
        return
    bot = await _owned_bot(cb, app)
    if bot is None:
        return
    if not cb.data or not app.confirmations.consume(("delete_bot", bot.id, bot.owner_id), cb.data.split(":")[-1]):
        await cb.answer("Подтверждение устарело.", show_alert=True)
        return
    username = bot.bot_username
    ok, _ = await botmanager.delete_personal_bot(app, bot.owner_id, bot.id)
    await state.clear()
    if not ok:
        await cb.answer(texts.MB_DELETE_FAILED, show_alert=True)
        return
    text, markup = await _home_data(app, cb.from_user.id, query="", page=0)
    await _edit(cb, app, texts.bot_deleted(username) + "\n\n" + text, markup)
    await cb.answer(texts.MB_DELETED)
