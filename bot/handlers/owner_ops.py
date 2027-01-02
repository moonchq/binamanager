"""Личная панель владельца основного бота."""

from __future__ import annotations

import secrets
from datetime import datetime
from urllib.parse import urlsplit

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from .. import keyboards as kb
from ..context import AppContext
from ..models import OwnerBroadcast
from ..rich import esc
from ..services import owner_access as access
from ..services import owner_broadcasts as broadcasts
from ..services.moderation import parse

router = Router(name="owner_ops")
SAFE_MODERATION = frozenset({"mute", "unmute", "ban", "unban", "warn", "unwarn", "del", "kick"})


class OwnerInput(StatesGroup):
    query = State()
    luna = State()
    luna_amount = State()
    luna_term = State()
    luna_days = State()
    broadcast = State()
    options = State()


def _private_owner(message: Message, app: AppContext, bot: Bot) -> bool:
    actor = message.from_user
    return bool(
        actor
        and not actor.is_bot
        and message.chat.type == "private"
        and message.chat.id == actor.id
        and access.is_panel_owner(app, actor.id, bot.id)
    )


def _button(text: str, action: str, **kwargs):
    return kb._btn(text, callback_data=f"oa:{action}", **kwargs)


def _screen(rows, back="home"):
    return kb._kb([*rows, [_button("Назад", back)]])


def _home():
    return kb._kb(
        [
            [_button("Luna", "luna"), _button("Рассылки", "mail")],
            [_button("Мультиботы", "bots:0"), _button("Группы", "groups:0")],
            [_button("Пользователи", "users:0"), _button("Доступ к группам", "access")],
        ]
    )


@router.message(Command("a"))
async def open_panel(message: Message, state: FSMContext, app: AppContext, bot: Bot) -> None:
    if _private_owner(message, app, bot):
        await state.clear()
        app.owner_confirm.set((message.chat.id, "session"), ("open", ()), 3600)
        await app.gw.send_message(message.chat.id, "<h4>Панель владельца Bina</h4>", _home())


def _page(value: str) -> int:
    return min(int(value), 9999) if value.isascii() and value.isdecimal() and len(value) <= 4 else 0


def _id(value: str) -> int:
    if len(value) <= 17 and value.removeprefix("-").isascii() and value.removeprefix("-").isdecimal():
        return int(value)
    return 0


def _nav(section: str, page: int, more: bool):
    return [
        *([_button("‹", f"{section}:{page - 1}")] if page else []),
        *([_button("›", f"{section}:{page + 1}")] if more else []),
    ]


def _confirmation(app: AppContext, uid: int, action: str, payload: tuple) -> InlineKeyboardMarkup:
    token = secrets.token_hex(12)
    app.owner_confirm.set((uid, token), (action, payload), 300)
    return _screen([[_button("Подтвердить", f"yes:{token}", style="danger")]])


@router.callback_query(F.data.startswith("oa:"))
async def panel_button(cb: CallbackQuery, state: FSMContext, app: AppContext, bot: Bot) -> None:
    uid = cb.from_user.id
    if (
        not cb.message
        or cb.message.chat.type != "private"
        or cb.message.chat.id != uid
        or cb.from_user.is_bot
        or not access.is_panel_owner(app, uid, bot.id)
    ):
        return
    if not app.owner_confirm.get((uid, "session")):
        await cb.answer("Откройте панель командой /a.", show_alert=True)
        return
    await cb.answer()
    _, section, *args = (cb.data or "").split(":")
    if section == "search" and args and args[0] in ("users", "groups"):
        await state.set_state(OwnerInput.query)
        await state.update_data(search=args[0])
        await _edit(app, cb, "Введите ID, username или название.", _screen([]))
    elif section in ("users", "groups"):
        await state.set_state(None)
        await _listing(app, state, cb, section, _page(args[0]) if args else 0, bot.id)
    elif section == "home":
        await state.clear()
        await _edit(app, cb, "<h4>Панель владельца Bina</h4>", _home())
    elif section == "access":
        await state.set_state(None)
        await _edit(
            app,
            cb,
            (
                "<h4>Доступ к группам</h4>"
                "<p>Если вы создатель, настройки открываются сразу. Для чужой группы выберите «Запросить доступ». "
                "Создатель получит кнопку подтверждения на 24 часа.</p>"
            ),
            _screen([[_button("Выбрать группу", "groups:0"), _button("Найти по ID", "search:groups")]]),
        )
    elif section == "luna":
        await state.set_state(OwnerInput.luna)
        await _edit(
            app,
            cb,
            "<h4>Luna</h4><p>Введите ID пользователя или его @username.</p>",
            _screen([[_button("Выбрать пользователя", "users:0")]]),
        )
    elif section == "user" and args and (target := _id(args[0])) > 0:
        await state.set_state(None)
        await _edit(app, cb, await _wallet(app, bot.id, target), _wallet_buttons(target, "users:0"))
    elif section == "lunaop" and len(args) == 2 and args[0] in ("give", "take") and (target := _id(args[1])) > 0:
        await state.update_data(luna_draft={"target": target, "sign": 1 if args[0] == "give" else -1})
        await state.set_state(OwnerInput.luna_amount)
        title = "Сколько Luna выдать?" if args[0] == "give" else "Сколько Luna списать?"
        await _edit(app, cb, title + " Введите число.", _screen([], f"user:{target}"))
    elif section == "lunaterm" and len(args) == 2:
        async with app.repo.owner.lock(uid):
            draft = (await state.get_data()).get("luna_draft", {})
            if await state.get_state() != OwnerInput.luna_term.state or draft.get("nonce") != args[0]:
                return
            if args[1] == "custom":
                await state.set_state(OwnerInput.luna_days)
                await _edit(
                    app, cb, "На сколько дней? Введите число от 1 до 366.", _screen([], f"user:{draft['target']}")
                )
            elif args[1] in ("0", "1", "7", "30"):
                await _luna_confirm(app, state, uid, draft, int(args[1]), cb)
    elif section == "bots":
        await state.set_state(None)
        page = _page(args[0]) if args else 0
        rows = (await app.repo.list_all_personal_bots())[page * 10 : page * 10 + 11]
        buttons = [[_button(row.bot_name[:40], f"mb:{row.id}")] for row in rows[:10]]
        await _edit(
            app,
            cb,
            "<b>Персональные боты</b>" if rows else "Ботов на этой странице нет.",
            _screen([*buttons, _nav("bots", page, len(rows) > 10)]),
        )
    elif section == "mb" and args and (bid := _id(args[0])) > 0:
        await _multibot(app, cb, bid)
    elif section == "group" and args and (gid := _id(args[0])) < 0:
        await _group(app, cb, bot, gid)
    elif section in ("config", "flag") and args and (gid := _id(args[0])) < 0:
        await _settings(app, cb, bot, gid, args[1] if len(args) > 1 and section == "flag" else "")
    elif section == "request" and args and (gid := _id(args[0])) < 0:
        await _request(app, cb, bot, gid)
    elif section in ("leave", "promote", "enable", "disable", "stopmail") and args:
        label = {
            "leave": "Выйти из группы?",
            "promote": "Выдать себе временные права Telegram?",
            "enable": "Включить персонального бота?",
            "disable": "Остановить персонального бота?",
            "stopmail": "Отменить следующие отправки?",
        }[section]
        await _edit(app, cb, label, _confirmation(app, uid, section, (args[0],)))
    elif section == "yes" and args:
        key = (uid, args[0])
        value = app.owner_confirm.get(key)
        if value and app.owner_confirm.consume(key, value):
            action, payload = value
            result = await _execute(app, bot, uid, action, payload)
            await _edit(app, cb, result, _screen([]))
    elif section in ("mail", "jobs", "new", "options", "preview", "queue"):
        await _mail_button(cb, state, app, bot, section, args)


async def _edit(app: AppContext, cb: CallbackQuery, body: str, markup) -> None:
    if cb.message:
        await app.gw.edit_message(cb.message.chat.id, cb.message.message_id, body, markup)


async def _listing(app: AppContext, state: FSMContext, cb: CallbackQuery, section: str, page: int, bot_id: int) -> None:
    query = (await state.get_data()).get(f"owner_{section}_query", "")
    if section == "users":
        users = await app.repo.owner.directory(query, page)
        values = [(uid, name or username or str(uid), "user") for uid, name, username in users]
    else:
        values = [(gid, title, "group") for gid, title in await app.repo.owner.chats(bot_id, query, page)]
    title = "Пользователи" if section == "users" else "Группы"
    buttons = [[_button(f"{name[:39]} · {key}", f"{kind}:{key}")] for key, name, kind in values[:10]]
    await _edit(
        app,
        cb,
        f"<b>{title}</b> · {page + 1}\n{esc(query)}" if values else "Совпадений нет.",
        _screen([*buttons, _nav(section, page, len(values) > 10), [_button("Поиск", f"search:{section}")]]),
    )


@router.message(OwnerInput.query, F.text)
async def search_input(message: Message, app: AppContext, bot: Bot, state: FSMContext) -> None:
    if not _private_owner(message, app, bot):
        return
    section = (await state.get_data()).get("search")
    if section not in ("groups", "users"):
        return
    value = (message.text or "").strip()[:100]
    await state.update_data({f"owner_{section}_query": value if value != "-" else ""})
    await state.set_state(None)
    await app.gw.send_message(message.chat.id, "Поиск готов.", _screen([[_button("Показать", f"{section}:0")]]))


async def _wallet(app: AppContext, bot_id: int, target: int) -> str:
    users = await app.repo.owner.directory(str(target), size=1)
    name = esc(users[0].name or users[0].username or str(target)) if users else str(target)
    balance = await app.repo.luna_balance(target)
    history = await app.repo.luna_history(target, 10)
    groups = await app.repo.owner.user_groups(target, bot_id)
    return (
        f"<b>{name}</b> · <code>{target}</code>\nБаланс — <b>{balance} Luna</b>\n"
        + "\n".join(
            f"{row.amount:+d} · {broadcasts.when_string(row.created_at)} · {esc(row.reason[:90])}" for row in history
        )
        + (
            "\n\nГруппы в базе\n" + "\n".join(f"{esc(title[:90])} · <code>{gid}</code>" for gid, title in groups)
            if groups
            else ""
        )
    )


def _wallet_buttons(uid: int, back: str = "luna"):
    return _screen(
        [[_button("Выдать Luna", f"lunaop:give:{uid}"), _button("Списать Luna", f"lunaop:take:{uid}")]], back
    )


@router.message(OwnerInput.luna, F.text)
async def luna_input(message: Message, app: AppContext, bot: Bot, state: FSMContext) -> None:
    if not _private_owner(message, app, bot):
        return
    value = (message.text or "").strip()
    target = _id(value)
    if not target and value.startswith("@") and not any(ch.isspace() for ch in value):
        candidates = await app.repo.owner.directory(value, size=2)
        target = candidates[0].uid if len(candidates) == 1 else 0
    if target <= 0:
        await message.answer("Введите только ID или один @username из базы.")
        return
    await state.set_state(None)
    await app.gw.send_message(message.chat.id, await _wallet(app, bot.id, target), _wallet_buttons(target))


@router.message(OwnerInput.luna_amount, F.text)
async def luna_amount(message: Message, app: AppContext, bot: Bot, state: FSMContext) -> None:
    if not _private_owner(message, app, bot):
        return
    uid = message.chat.id
    async with app.repo.owner.lock(uid):
        if await state.get_state() != OwnerInput.luna_amount.state:
            return
        amount = _id((message.text or "").strip())
        if not 1 <= amount <= 1_000_000_000:
            await message.answer("Введите целое число от 1 до 1 000 000 000.")
            return
        draft = (await state.get_data()).get("luna_draft")
        if not draft:
            return
        nonce = secrets.token_hex(8)
        await state.update_data(luna_draft={**draft, "amount": amount * draft["sign"], "nonce": nonce})
        await state.set_state(OwnerInput.luna_term)
        await app.gw.send_message(
            uid,
            "На какой срок?",
            _screen(
                [
                    [_button("Без срока", f"lunaterm:{nonce}:0")],
                    [
                        _button("1 день", f"lunaterm:{nonce}:1"),
                        _button("7 дней", f"lunaterm:{nonce}:7"),
                        _button("30 дней", f"lunaterm:{nonce}:30"),
                    ],
                    [_button("Другой срок", f"lunaterm:{nonce}:custom")],
                ],
                f"user:{draft['target']}",
            ),
        )


@router.message(OwnerInput.luna_days, F.text)
async def luna_days(message: Message, app: AppContext, bot: Bot, state: FSMContext) -> None:
    if not _private_owner(message, app, bot):
        return
    uid = message.chat.id
    async with app.repo.owner.lock(uid):
        if await state.get_state() != OwnerInput.luna_days.state:
            return
        days = _id((message.text or "").strip())
        if not 1 <= days <= 366:
            await message.answer("Введите число дней от 1 до 366.")
            return
        draft = (await state.get_data()).get("luna_draft")
        if draft:
            await _luna_confirm(app, state, uid, draft, days)


async def _luna_confirm(
    app: AppContext, state: FSMContext, uid: int, draft: dict, days: int, cb: CallbackQuery | None = None
) -> None:
    target, amount = draft["target"], draft["amount"]
    await state.set_state(None)
    await state.update_data(luna_draft=None)
    action = "Выдать" if amount > 0 else "Списать"
    term = f" · на {days} дн." if days else " · без срока"
    body = f"{action} <b>{abs(amount)} Luna</b>{term}\nПользователь <code>{target}</code>"
    markup = _confirmation(app, uid, "luna", (target, amount, days * 86400))
    if cb:
        await _edit(app, cb, body, markup)
    else:
        await app.gw.send_message(uid, body, markup)


async def _multibot(app: AppContext, cb: CallbackQuery, bid: int) -> None:
    row = await app.repo.get_personal_bot(bid)
    if not row:
        await _edit(app, cb, "Бот не найден.", _screen([], "bots:0"))
        return
    buttons = [
        [_button("Отключить" if row.is_active else "Включить", f"{'disable' if row.is_active else 'enable'}:{bid}")]
    ]
    if row.bot_username and row.bot_username.isascii() and row.bot_username.replace("_", "").isalnum():
        buttons.append([kb._btn("Открыть бота", url=f"https://t.me/{row.bot_username}")])
    running = bool(app.multibots and app.multibots.is_running(bid))
    await _edit(
        app,
        cb,
        f"<b>{esc(row.bot_name)}</b> · @{esc(row.bot_username or '—')}\n"
        f"Владелец — <code>{row.owner_id}</code>\n"
        f"{'Запущен' if running else 'Остановлен'} · {esc(row.runtime_status or 'неизвестно')}",
        _screen(buttons, "bots:0"),
    )


async def _group(app: AppContext, cb: CallbackQuery, bot: Bot, gid: int) -> None:
    try:
        chat = await bot.get_chat(gid)
        rights = await bot.get_chat_member(gid, bot.id)
        count = await bot.get_chat_member_count(gid)
    except (TelegramAPIError, OSError):
        await _edit(app, cb, "Группа недоступна.", _screen([], "groups:0"))
        return
    if rights.status not in ("creator", "administrator", "member", "restricted"):
        await _edit(app, cb, "Бота нет в группе.", _screen([], "groups:0"))
        return
    creator = await access.allowed(app, gid, cb.from_user.id, bot.id)
    row = await app.repo.owner.access(gid)
    mine = row if row and row.owner_id == cb.from_user.id else None
    status = "требуется согласие создателя"
    waiting = False
    if creator == cb.from_user.id:
        status = "вы создатель"
    elif creator and mine:
        status = f"разрешён до {broadcasts.when_string(mine.until)} (Екатеринбург)"
    elif mine:
        if mine.status == "pending" and mine.until > app.repo.now():
            status, waiting = "ждёт решения создателя", True
        elif mine.status == "rejected":
            status = "запрос отклонён"
        elif mine.status == "revoked":
            status = "отозван"
        elif mine.until <= app.repo.now():
            status = "срок истёк"

    buttons = [[_button("Обновить", f"group:{gid}")]]
    if creator:
        buttons.append([_button("Настройки", f"config:{gid}"), _button("Выдать админку", f"promote:{gid}")])
        buttons.append([kb._btn("Защита и наказания", callback_data=f"ow:o:{gid}")])
        buttons.append([_button("Выйти из группы", f"leave:{gid}")])
    elif not waiting:
        buttons.insert(0, [_button("Запросить доступ", f"request:{gid}")])
    visible = {
        "can_delete_messages": "удаление",
        "can_restrict_members": "ограничения",
        "can_promote_members": "назначение",
        "can_pin_messages": "закрепление",
        "can_invite_users": "приглашение",
    }
    grants = ", ".join(label for key, label in visible.items() if getattr(rights, key, False))
    await _edit(
        app,
        cb,
        f"<b>{esc(chat.title or str(gid))}</b>\nID <code>{gid}</code> · участников {count}\n"
        f"Права бота · {grants or 'обычный участник'}\nДоступ · {status}",
        _screen(buttons, "groups:0"),
    )


async def _request(app: AppContext, cb: CallbackQuery, bot: Bot, gid: int) -> None:
    async with app.repo.owner.lock(gid):
        creator = await access.creator_id(app, gid)
        if not creator or creator == cb.from_user.id:
            await _edit(app, cb, "Создатель недоступен или доступ уже есть.", _screen([], f"group:{gid}"))
            return
        token = await app.repo.owner.request(gid, cb.from_user.id, creator)
        if not token:
            await _edit(app, cb, "Запрос или доступ уже действует.", _screen([], f"group:{gid}"))
            return
        markup = kb._kb(
            [
                [
                    kb._btn("Разрешить на 24 ч", callback_data=f"ga:active:{token}"),
                    kb._btn("Отказать", callback_data=f"ga:rejected:{token}"),
                ]
            ]
        )
        text = f"Владелец Bina <code>{cb.from_user.id}</code> просит доступ к группе <code>{gid}</code> на 24 часа."
        if (
            not await app.gw.send_ephemeral(gid, creator, text, markup)
            and await app.gw.send_message(creator, text, markup) is None
        ):
            await app.repo.owner.change_access(gid, token, cb.from_user.id, creator, "rejected")
            await _edit(app, cb, "Telegram не доставил запрос создателю.", _screen([], f"group:{gid}"))
            return
        await app.repo.owner.audit(gid, cb.from_user.id, creator, "Запрос временного доступа")
    await _edit(
        app,
        cb,
        "Запрос отправлен создателю. Сообщу в личке, когда он ответит.",
        _screen([[_button("Проверить статус", f"group:{gid}")]], "groups:0"),
    )


@router.callback_query(F.data.regexp(r"^ga:(active|rejected|revoked):[0-9a-f]{24}$"))
async def creator_answer(cb: CallbackQuery, app: AppContext, bot: Bot) -> None:
    if not cb.message or not access.is_panel_bot(app, bot.id):
        return
    _, action, token = (cb.data or "").split(":")
    if cb.message.chat.type == "private" and cb.message.chat.id == cb.from_user.id:
        row = await app.repo.owner.access_token(token)
        if not row or row.creator_id != cb.from_user.id:
            return
        gid = row.chat_id
    elif cb.message.chat.type in ("group", "supergroup"):
        gid = cb.message.chat.id
    else:
        return
    async with app.repo.owner.lock(gid):
        creator = await access.creator_id(app, gid)
        if creator != cb.from_user.id:
            return
        if not await app.repo.owner.change_access(gid, token, app.panel_owner_id, creator, action):
            await cb.answer("Запрос закрыт или истёк.")
            return
        result = {"active": "Доступ выдан на 24 часа.", "rejected": "Запрос отклонён.", "revoked": "Доступ отозван."}[
            action
        ]
        markup = kb._kb([[kb._btn("Отозвать", callback_data=f"ga:revoked:{token}")]]) if action == "active" else None
        await cb.answer(result)
        if cb.message.chat.type == "private":
            await app.gw.edit_message(creator, cb.message.message_id, result, markup)
        else:
            await app.gw.send_ephemeral(gid, creator, result, markup)
    if action == "revoked":
        await access.cleanup_admins(app, bot)
    try:
        await app.gw.send_message(
            app.panel_owner_id,
            f"Доступ к группе <code>{gid}</code>\n{result}",
            _screen([[_button("Открыть группу", f"group:{gid}")]], "groups:0"),
        )
    except (TelegramAPIError, OSError):
        # Решение уже сохранено. Статус можно обновить через карточку группы.
        pass


@router.message(Command("bina_access"), F.chat.type.in_(("group", "supergroup")))
async def access_overview(message: Message, command, app: AppContext, bot: Bot) -> None:
    actor = message.from_user
    gid = message.chat.id
    if (
        not actor
        or message.sender_chat
        or not access.is_panel_bot(app, bot.id)
        or await access.creator_id(app, gid) != actor.id
    ):
        return
    page = _page(command.args or "")
    records = await app.repo.owner.audit_rows(gid, page * 10)
    body = "<b>Журнал доступа Bina</b>\n" + (
        "\n".join(
            f"{broadcasts.when_string(row.created_at)} · {row.actor_id} · {esc(row.action)}" for row in records[:10]
        )
        or "Действий нет."
    )
    if len(records) > 10:
        body += f"\nСледующая страница · /bina_access {page + 1}"
    row = await app.repo.owner.access(gid)
    markup = None
    if row and row.status in ("pending", "active") and row.until > app.repo.now() and row.creator_id == actor.id:
        markup = kb._kb([[kb._btn("Отозвать / отменить", callback_data=f"ga:revoked:{row.token}")]])
    await app.gw.send_ephemeral(gid, actor.id, body, markup)


async def delegated(message: Message, app: AppContext, bot: Bot) -> None:
    actor = message.from_user
    if (
        not actor
        or message.sender_chat
        or message.chat.type not in ("group", "supergroup")
        or not access.is_panel_owner(app, actor.id, bot.id)
    ):
        return
    command = parse("/" + (message.text or "").lstrip()[1:].lstrip(), app.bot_username)
    if not command or command.hint or command.action not in SAFE_MODERATION:
        return
    gid = message.chat.id
    async with app.repo.owner.lock(gid):
        creator = await access.allowed(app, gid, actor.id, bot.id)
        group = await app.repo.get_group(gid)
        if not creator or not group or group.owner_bot_id not in (None, bot.id):
            return
        await app.repo.owner.audit(
            gid, actor.id, creator, f"Команда через запятую · {command.action} · сообщение {message.message_id}"
        )
        from ..services.ranks import Rank
        from .moderation import moderation

        await moderation(message, app, command, delegated_rank=Rank.OWNER)


async def _execute(app: AppContext, bot: Bot, uid: int, action: str, payload: tuple) -> str:
    if not access.is_panel_owner(app, uid, bot.id):
        return "Недоступно."
    if action == "luna":
        target, amount, seconds = payload
        if not await app.repo.owner.luna(target, amount, seconds, secrets.token_hex(12)):
            return "Недостаточно Luna или неверное количество."
        return await _wallet(app, bot.id, target)
    if action == "queue":
        broadcast = OwnerBroadcast(
            **payload[0], id=secrets.token_hex(12), owner_id=uid, bot_id=bot.id, status="scheduled", cycle=0
        )
        await app.repo.owner.add_broadcast(broadcast)
        return f"Рассылка <code>{broadcast.id}</code> поставлена в очередь."
    if action == "stopmail":
        previous = await app.repo.owner.broadcast(payload[0], uid, bot.id)
        if not previous or not await app.repo.owner.cancel_broadcast(previous.id, uid, bot.id):
            return "Рассылка уже завершена или недоступна."
        counts = await app.repo.owner.broadcast_totals(previous.id, previous.cycle)
        return (
            "Рассылка отменена. "
            f"Доставлено — {counts.get('sent', 0) + counts.get('unpinned', 0)}, "
            f"частично — {counts.get('partial', 0)}, не доставлено — {counts.get('failed', 0)}, "
            f"результат неизвестен — {counts.get('unknown', 0)}, в обработке — {counts.get('sending', 0)}."
        )
    if action in ("enable", "disable"):
        bid = _id(payload[0])
        row = await app.repo.get_personal_bot(bid) if bid > 0 else None
        if not row or not app.multibots:
            return "Персональный бот недоступен."
        from ..services.bot_plans import EXPIRED, entitled

        if action == "enable" and not entitled(row.subscription_until, app.repo.now()):
            return EXPIRED
        await app.repo.update_personal_bot(bid, is_active=action == "enable")
        if action == "disable":
            await app.multibots.stop_by_id(bid)
            return "Бот остановлен."
        return "Бот запущен." if await app.multibots.start_by_id(bid) else "Запуск не удался. Проверьте статус."
    gid = _id(payload[0])
    if gid >= 0:
        return "Некорректная группа."
    async with app.repo.owner.lock(gid):
        creator = await access.allowed(app, gid, uid, bot.id)
        if not creator:
            return "Нет согласия создателя."
        try:
            if action == "promote":
                return await access.issue_admin(app, bot, gid, uid, creator)
            if action == "leave":
                grant = await app.repo.owner.access(gid)
                if grant and grant.admin_issued:
                    return "Сначала отзовите доступ и дождитесь снятия временных прав."
                await app.repo.owner.audit(gid, uid, creator, "Запрошен выход бота из группы")
                if await bot.leave_chat(gid):
                    await app.repo.owner.audit(gid, uid, creator, "Бот покинул группу")
                    await app.repo.owner.track_chat(bot.id, gid, "", False)
                    group = await app.repo.get_group(gid)
                    if group and group.owner_bot_id in (None, bot.id):
                        await app.repo.delete_group(gid)
                    return "Бот вышел."
        except (TelegramAPIError, OSError):
            return "Telegram отклонил действие."
    return "Действие недоступно."


def _draft_menu():
    return _screen(
        [
            [_button("Параметры и кнопки", "options")],
            [_button("Предпросмотр", "preview"), _button("Отправить / запланировать", "queue")],
        ],
        "mail",
    )


async def _mail_button(
    cb: CallbackQuery, state: FSMContext, app: AppContext, bot: Bot, section: str, args: list[str]
) -> None:
    uid = cb.from_user.id
    if section == "mail":
        await state.clear()
        await _edit(
            app,
            cb,
            "<h4>Рассылки</h4>",
            _screen(
                [
                    [_button("Создать", "new"), _button("Расписание и история", "jobs:0")],
                ]
            ),
        )
        return
    if section == "jobs":
        page = _page(args[0]) if args else 0
        rows = await app.repo.owner.broadcasts(uid, bot.id, page)
        states = {"scheduled": "запланирована", "running": "отправляется", "done": "завершена", "cancelled": "отменена"}
        body = "<b>Рассылки · Екатеринбург</b>\n" + (
            "\n".join(
                f"<code>{row.id}</code> · {broadcasts.when_string(row.due_at)} · {states.get(row.status, 'неизвестно')}"
                for row in rows[:10]
            )
            or "Рассылок нет."
        )
        buttons = [
            [_button(f"Отменить {row.id[:8]}", f"stopmail:{row.id}")]
            for row in rows[:10]
            if row.status in ("scheduled", "running")
        ]
        await _edit(app, cb, body, _screen([*buttons, _nav("jobs", page, len(rows) > 10)], "mail"))
        return
    if section == "new":
        await state.set_data(
            {
                "draft": {
                    "source_ids": [],
                    "audience": "groups",
                    "buttons": [],
                    "due_at": 0,
                    "repeat_seconds": 0,
                    "delete_seconds": 0,
                    "pin": False,
                }
            }
        )
        await state.set_state(OwnerInput.broadcast)
        await _edit(
            app, cb, "Пришлите одно сообщение или один альбом. После получения откройте параметры.", _draft_menu()
        )
        return
    data = await state.get_data()
    draft = data.get("draft")
    if not draft:
        await _edit(app, cb, "Черновик закрыт.", _screen([], "mail"))
        return
    if section == "options":
        await state.set_state(OwnerInput.options)
        await _edit(
            app,
            cb,
            (
                "<b>Параметры · Екатеринбург</b>\n"
                "Первая строка · аудитория | время | повтор | закреп | удаление через минуты\n"
                "<code>группы | сейчас | нет | нет | 0</code>\n"
                "Аудитория · группы, лс, все. Дата · ГГГГ-ММ-ДД ЧЧ:ММ.\n"
                "Повтор · нет, час, день, неделя. Закреп · да или нет.\n"
                "Кнопки со второй строки · <code>Название | https://example.com</code>\n"
                "Для альбома оставьте только первую строку."
            ),
            _draft_menu(),
        )
        return
    if not draft["source_ids"]:
        await _edit(app, cb, "Сначала пришлите содержимое.", _draft_menu())
        return
    if section == "preview":
        try:
            ids = await broadcasts.copy(bot, uid, uid, draft["source_ids"], draft["buttons"])
        except (TelegramAPIError, OSError):
            await app.gw.send_message(uid, "Telegram не смог скопировать исходное сообщение.", _draft_menu())
            return
        if len(ids) != len(draft["source_ids"]):
            await app.gw.send_message(
                uid, "Telegram скопировал альбом частично. Пришлите исходник заново.", _draft_menu()
            )
            return
        await state.update_data(previewed=draft)
        await app.gw.send_message(uid, "Предпросмотр готов.", _draft_menu())
    elif section == "queue":
        if data.get("previewed") != draft:
            await _edit(app, cb, "Сначала проверьте предпросмотр текущего черновика.", _draft_menu())
            return
        payload = dict(draft, due_at=max(app.repo.now(), draft["due_at"]))
        time = broadcasts.when_string(payload["due_at"])
        await state.clear()
        await app.gw.send_message(
            uid,
            f"<b>Подтвердить рассылку?</b>\n{time} · Екатеринбург\n"
            f"Получатели · { {'groups': 'группы', 'private': 'личные чаты', 'all': 'все'}[str(payload['audience'])] }",
            _confirmation(app, uid, "queue", (payload,)),
        )


@router.message(OwnerInput.broadcast)
async def broadcast_source(message: Message, app: AppContext, bot: Bot, state: FSMContext) -> None:
    if not _private_owner(message, app, bot):
        return
    if message.content_type not in {
        "text",
        "photo",
        "video",
        "document",
        "voice",
        "sticker",
        "audio",
        "animation",
        "video_note",
    }:
        await message.answer("Этот тип сообщения не поддерживает копирование в рассылке.")
        return
    async with app.repo.owner.lock(message.chat.id):
        data = await state.get_data()
        draft = data.get("draft")
        if not draft:
            return
        draft = dict(draft)
        same_album = message.media_group_id and message.media_group_id == data.get("album")
        if same_album:
            draft["source_ids"] = sorted({*draft["source_ids"], message.message_id})[:10]
        else:
            draft["source_ids"] = [message.message_id]
        if message.media_group_id:
            draft["buttons"] = []
        await state.update_data(draft=draft, album=message.media_group_id, previewed=None)
    if not same_album:
        await app.gw.send_message(message.chat.id, "Содержимое получено.", _draft_menu())


def _options(text: str, album: bool, now: int) -> dict | None:
    rows = [line.strip() for line in text.splitlines() if line.strip()]
    if not rows or len(rows) > 11 or (album and len(rows) != 1):
        return None
    parts = [piece.strip().lower() for piece in rows[0].split("|")]
    if len(parts) != 5:
        return None
    audience, raw_time, repeat, pin, minutes = parts
    targets = {"группы": "groups", "лс": "private", "все": "all"}
    timer = _id(minutes)
    if (
        audience not in targets
        or repeat not in broadcasts.REPEAT
        or pin not in ("да", "нет")
        or not minutes.isascii()
        or not minutes.isdecimal()
        or not 0 <= timer <= 2820
        or len(minutes) > 4
    ):
        return None
    if raw_time == "сейчас":
        due = 0
    else:
        try:
            due = int(datetime.strptime(raw_time, "%Y-%m-%d %H:%M").replace(tzinfo=broadcasts.ZONE).timestamp())
        except (ValueError, OverflowError):
            return None
        if due < now:
            return None
    buttons = []
    for line in rows[1:]:
        title, sep, url = line.partition("|")
        title, url = title.strip(), url.strip()
        try:
            parsed = urlsplit(url)
        except ValueError:
            return None
        if (
            not sep
            or not 1 <= len(title) <= 64
            or len(url) > 2048
            or parsed.scheme not in ("https", "http")
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or any(ch.isspace() for ch in url)
        ):
            return None
        buttons.append([title, url])
    return {
        "audience": targets[audience],
        "due_at": due,
        "repeat_seconds": broadcasts.REPEAT[repeat],
        "pin": pin == "да",
        "delete_seconds": timer * 60,
        "buttons": buttons,
    }


@router.message(OwnerInput.options, F.text)
async def broadcast_options(message: Message, app: AppContext, bot: Bot, state: FSMContext) -> None:
    if not _private_owner(message, app, bot):
        return
    data = await state.get_data()
    draft = data.get("draft")
    opts = _options(message.text or "", bool(data.get("album")), app.repo.now())
    if not draft or opts is None:
        await message.answer("Проверьте параметры. Пример · группы | сейчас | нет | нет | 0")
        return
    await state.update_data(draft={**draft, **opts}, previewed=None)
    await state.set_state(OwnerInput.broadcast)
    await app.gw.send_message(message.chat.id, "Параметры сохранены.", _draft_menu())


_FLAGS = {
    "ads": ("ads_enabled", "Антиреклама"),
    "flood": ("flood_enabled", "Антифлуд"),
    "sub": ("sub_enabled", "Подписка"),
    "mat": ("mat_enabled", "Антимат"),
    "nsfw": ("nsfw_enabled", "Анти-18+"),
    "voice": ("voice_text_enabled", "Голос → текст"),
}


async def _settings(app: AppContext, cb: CallbackQuery, bot: Bot, gid: int, change: str) -> None:
    async with app.repo.owner.lock(gid):
        creator = await access.allowed(app, gid, cb.from_user.id, bot.id)
        group = await app.repo.get_group(gid)
        if creator and not group:
            try:
                info = await bot.get_chat(gid)
            except (TelegramAPIError, OSError):
                info = None
            if info and info.type in ("group", "supergroup"):
                group = await app.repo.register_group(gid, info.title or str(gid), owner_bot_id=bot.id)
        if not creator or not group or group.owner_bot_id not in (None, bot.id):
            await _edit(app, cb, "Нет доступа к настройкам этой группы.", _screen([], f"group:{gid}"))
            return
        key, _, status = change.partition(".")
        if key in _FLAGS and status in ("on", "off"):
            column, title = _FLAGS[key]
            if getattr(group, column) != (status == "on"):
                await app.repo.owner.audit(gid, cb.from_user.id, creator, f"Настройка · {title} · {status}")
                group = await app.repo.update_group(gid, **{column: status == "on"})
        if not group:
            return
        buttons = []
        for field, (column, title) in _FLAGS.items():
            value = getattr(group, column)
            buttons.append(
                [_button(f"{'🟢' if value else '⚪'} {title}", f"flag:{gid}:{field}.{'off' if value else 'on'}")]
            )
        await _edit(app, cb, f"<b>Настройки · {esc(group.title)}</b>", _screen(buttons, f"group:{gid}"))
