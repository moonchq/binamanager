"""Мультиботы: создание и управление персональными ботами (310 Luna).

Сценарий: владелец нажимает «Создать», получает инструкцию BotFather, присылает
токен. Токен проверяется через Telegram Bot API до списания Luna. Совпадение
отпечатка токена с уже добавленным ботом исключает повторную оплату. При любом
сбое после списания Luna возвращаются.

Токен не пишется в журнал и не показывается в сообщениях. В FSM он живёт только
до подтверждения, затем стирается из состояния.
"""

from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from .. import keyboards as kb
from .. import texts
from ..context import AppContext
from ..services import botmanager
from ..services.botmanager import BOT_PRICE, validate_token
from .common import is_main_bot

log = logging.getLogger(__name__)
router = Router(name="multibots")


class BotFlow(StatesGroup):
    token = State()
    confirm = State()


def _private(cb: CallbackQuery) -> bool:
    return cb.message is not None and cb.message.chat.type == "private"


async def _authorized(cb: CallbackQuery, app: AppContext) -> bool:
    if not _private(cb):
        await cb.answer("Мультиботы доступны в личке с ботом.", show_alert=True)
        return False
    if not app.perms.is_owner(cb.from_user.id):
        await cb.answer("Управлять ботами может только создатель этого бота.", show_alert=True)
        return False
    return True


async def _edit(cb: CallbackQuery, app: AppContext, text: str, markup) -> None:
    await app.gw.edit_message(cb.message.chat.id, cb.message.message_id, text, markup)


async def _bots_for(app: AppContext, uid: int):
    main = is_main_bot(app)
    bots = (await app.repo.list_all_personal_bots() if main
            else await app.repo.list_personal_bots(uid))
    counts = {b.id: await app.repo.count_bot_groups(b.id) for b in bots}
    return main, bots, counts


async def _home(cb: CallbackQuery, app: AppContext) -> None:
    uid = cb.from_user.id
    balance = await app.repo.luna_balance(uid)
    main, bots, counts = await _bots_for(app, uid)
    await _edit(cb, app, texts.my_bots(balance, bots, BOT_PRICE, counts, show_owner=main),
                kb.bots_list_kb(bots))


async def _own_bot(app: AppContext, uid: int, bot_id: int):
    bot = await app.repo.get_personal_bot(bot_id)
    if bot is None:
        return None
    # Основной Bina видит и обслуживает всех ботов, персональный — только своих.
    if bot.owner_id != uid and not is_main_bot(app):
        return None
    return bot


@router.callback_query(F.data.in_({"mb:home", "mb:list"}))
async def mb_home(cb: CallbackQuery, app: AppContext, state: FSMContext) -> None:
    if not await _authorized(cb, app):
        return
    await state.clear()
    await _home(cb, app)
    await cb.answer()


@router.callback_query(F.data == "mb:new")
async def mb_new(cb: CallbackQuery, app: AppContext, state: FSMContext) -> None:
    if not await _authorized(cb, app):
        return
    uid = cb.from_user.id
    balance = await app.repo.luna_balance(uid)
    if balance < BOT_PRICE:
        await cb.answer(f"Нужно {BOT_PRICE} Luna, на балансе {balance}.", show_alert=True)
        return
    await state.clear()
    await state.set_state(BotFlow.token)
    await _edit(cb, app, texts.bot_create_instruction(BOT_PRICE, balance), kb.bot_cancel_kb())
    await cb.answer()


@router.message(StateFilter(BotFlow.token), F.chat.type == "private")
async def mb_token(message: Message, app: AppContext, state: FSMContext) -> None:
    if message.from_user is None or not app.perms.is_owner(message.from_user.id):
        await state.clear()
        return
    token = (message.text or "").strip()
    if token.startswith(("/", "!", ".")):
        await state.clear()
        _, bots, _ = await _bots_for(app, message.from_user.id)
        await app.gw.send_message(message.chat.id, "Создание отменено. Откройте /a → Мультиботы.",
                                  kb.bots_list_kb(bots))
        return
    if not token:
        await app.tidy.transient(message.chat.id, "Пришлите токен текстом или нажмите «Отмена».")
        return
    # Сообщение с токеном — служебное: удаляем, чтобы не осталось в истории.
    try:
        await app.gw.delete_message(message.chat.id, message.message_id)
    except Exception:  # noqa: BLE001
        pass
    status = await app.gw.send_message(message.chat.id, texts.bot_token_checking())
    if app.cipher is None:
        app.tidy.junk(message.chat.id, status)
        await app.gw.send_message(
            message.chat.id,
            texts.bot_token_invalid("Шифрование токенов не настроено."),
            kb.bot_cancel_kb(),
        )
        return
    info, error = await validate_token(token)
    if info is None:
        app.tidy.junk(message.chat.id, status)
        await app.gw.send_message(message.chat.id, texts.bot_token_invalid(error), kb.bot_cancel_kb())
        return
    existing = await app.repo.get_personal_bot_by_token_hash(
        app.cipher.fingerprint(token)
    )
    if existing is not None:
        app.tidy.junk(message.chat.id, status)
        await app.gw.send_message(
            message.chat.id,
            texts.bot_token_invalid("Этот токен уже добавлен в Bina."),
            kb.bot_cancel_kb(),
        )
        return
    balance = await app.repo.luna_balance(message.from_user.id)
    await state.set_state(BotFlow.confirm)
    await state.update_data(token=token, info_id=info.id, info_username=info.username,
                            info_name=info.name)
    app.tidy.junk(message.chat.id, status)
    await app.gw.send_message(message.chat.id, texts.bot_confirm(info, BOT_PRICE, balance),
                             kb.bot_confirm_kb())


@router.callback_query(F.data == "mb:create")
async def mb_create(cb: CallbackQuery, app: AppContext, state: FSMContext) -> None:
    if not await _authorized(cb, app):
        return
    data = await state.get_data()
    token = data.get("token")
    if not token:
        await cb.answer("Токен не найден. Начните создание заново.", show_alert=True)
        await state.clear()
        await _home(cb, app)
        return
    await cb.answer("Проверяю и создаю…")
    result = await botmanager.create_personal_bot(app, cb.from_user.id, token)
    # Токен больше не нужен в состоянии.
    await state.clear()
    balance = await app.repo.luna_balance(cb.from_user.id)
    if result.ok and result.info is not None:
        await _edit(cb, app, texts.bot_created(result.info, balance, BOT_PRICE),
                    kb.bot_created_kb(result.bot_id))
        return
    text = texts.bot_create_error(result.error, balance)
    if result.insufficient:
        text += "\nПополните баланс и попробуйте снова."
    await _edit(cb, app, text, kb.bot_cancel_kb())


@router.callback_query(F.data == "mb:cancel")
async def mb_cancel(cb: CallbackQuery, app: AppContext, state: FSMContext) -> None:
    if not await _authorized(cb, app):
        return
    await state.clear()
    await _home(cb, app)
    await cb.answer("Отменено")


@router.callback_query(F.data.startswith("mb:b:"))
async def mb_bot(cb: CallbackQuery, app: AppContext, state: FSMContext) -> None:
    if not await _authorized(cb, app):
        return
    await state.clear()
    bot = await _own_bot(app, cb.from_user.id, int(cb.data.split(":")[2]))
    if bot is None:
        await cb.answer("Бот не найден.", show_alert=True)
        return
    groups = await app.repo.list_bot_groups(bot.id)
    await _edit(cb, app, texts.bot_panel(bot, len(groups), BOT_PRICE),
                kb.bot_panel_kb(bot.id, bot.is_active))
    await cb.answer()


@router.callback_query(F.data.startswith("mb:t:"))
async def mb_toggle(cb: CallbackQuery, app: AppContext) -> None:
    if not await _authorized(cb, app):
        return
    bot = await _own_bot(app, cb.from_user.id, int(cb.data.split(":")[2]))
    if bot is None:
        await cb.answer("Бот не найден.", show_alert=True)
        return
    ok, message = await botmanager.set_bot_active(
        app, bot.owner_id if is_main_bot(app) else cb.from_user.id, bot.id, not bot.is_active
    )
    bot = await app.repo.get_personal_bot(bot.id)
    groups = await app.repo.list_bot_groups(bot.id)
    await _edit(cb, app, texts.bot_panel(bot, len(groups), BOT_PRICE),
                kb.bot_panel_kb(bot.id, bot.is_active))
    await cb.answer(message, show_alert=not ok)


@router.callback_query(F.data.startswith("mb:g:"))
async def mb_groups(cb: CallbackQuery, app: AppContext) -> None:
    if not await _authorized(cb, app):
        return
    bot = await _own_bot(app, cb.from_user.id, int(cb.data.split(":")[2]))
    if bot is None:
        await cb.answer("Бот не найден.", show_alert=True)
        return
    groups = await app.repo.list_bot_groups(bot.id)
    await _edit(cb, app, texts.bot_groups_view(bot, groups), kb.bot_groups_kb(bot, groups))
    await cb.answer()


@router.callback_query(F.data.startswith("mb:gr:"))
async def mb_group_remove(cb: CallbackQuery, app: AppContext) -> None:
    if not await _authorized(cb, app):
        return
    try:
        _, _, bot_s, group_s = cb.data.split(":")
        bot_id, group_id = int(bot_s), int(group_s)
    except ValueError:
        await cb.answer()
        return
    bot = await _own_bot(app, cb.from_user.id, bot_id)
    if bot is None:
        await cb.answer("Бот не найден.", show_alert=True)
        return
    removed = await app.repo.remove_bot_group(bot_id, group_id)
    groups = await app.repo.list_bot_groups(bot_id)
    await _edit(cb, app, texts.bot_groups_view(bot, groups), kb.bot_groups_kb(bot, groups))
    await cb.answer("Группа убрана из списка" if removed else "Группа уже убрана")


@router.callback_query(F.data.startswith("mb:da:"))
async def mb_delete_ask(cb: CallbackQuery, app: AppContext) -> None:
    if not await _authorized(cb, app):
        return
    bot = await _own_bot(app, cb.from_user.id, int(cb.data.split(":")[2]))
    if bot is None:
        await cb.answer("Бот не найден.", show_alert=True)
        return
    await _edit(cb, app, texts.bot_delete_ask(bot), kb.bot_delete_kb(bot.id))
    await cb.answer()


@router.callback_query(F.data.startswith("mb:d:"))
async def mb_delete(cb: CallbackQuery, app: AppContext, state: FSMContext) -> None:
    if not await _authorized(cb, app):
        return
    bot = await _own_bot(app, cb.from_user.id, int(cb.data.split(":")[2]))
    if bot is None:
        await cb.answer("Бот не найден.", show_alert=True)
        return
    username = bot.bot_username
    ok, _ = await botmanager.delete_personal_bot(
        app, bot.owner_id if is_main_bot(app) else cb.from_user.id, bot.id
    )
    await state.clear()
    if not ok:
        await cb.answer("Не удалось удалить бота.", show_alert=True)
        return
    balance = await app.repo.luna_balance(cb.from_user.id)
    main, bots, counts = await _bots_for(app, cb.from_user.id)
    await _edit(cb, app, texts.bot_deleted(username) + "\n\n" +
                texts.my_bots(balance, bots, BOT_PRICE, counts, show_owner=main),
                kb.bots_list_kb(bots))
    await cb.answer("Бот удалён")
