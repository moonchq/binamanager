"""Браки внутри группы и краткие ответы на команды."""

from __future__ import annotations

import asyncio
import logging
import secrets
from datetime import UTC, datetime

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.types import CallbackQuery, Message, User
from sqlalchemy.exc import SQLAlchemyError

from .. import keyboards as kb
from ..context import AppContext
from ..models import Marriage
from ..repository import Repository
from ..rich import esc, mention
from ..services.ranks import Rank
from ..telegram_gateway import member_info_from
from .common import is_main_bot, owns_group

log = logging.getLogger(__name__)
router = Router(name="marriages")
DETECTIVE_PRICE = 10
MANAGEMENT = frozenset(
    {
        "marriage_price",
        "marriage_pair",
        "divorce_pair",
        "marriage_reset",
        "marriage_left",
        "marriage_auto",
    }
)
MARRIAGE_COMMANDS = MANAGEMENT | {
    "marry",
    "wed_accept",
    "wed_decline",
    "divorce",
    "my_marriage",
    "user_marriage",
    "marriages",
    "marriage_top",
    "marriage_extend",
    "detective",
}


def _number(text: str, minimum: int, maximum: int) -> int | None:
    if text.isascii() and text.isdecimal() and len(text) <= len(str(maximum)):
        value = int(text)
        if minimum <= value <= maximum:
            return value
    return None


async def _member(bot: Bot, gid: int, uid: int) -> User | None:
    try:
        row = await bot.get_chat_member(gid, uid)
    except (TelegramAPIError, OSError):
        return None
    return row.user if member_info_from(row).is_member and not row.user.is_bot else None


async def _target(app: AppContext, message: Message, bot: Bot, word: str) -> User | None:
    uid: int | None
    supposed_username = None
    if not word:
        reply = message.reply_to_message
        if not reply or reply.sender_chat or not reply.from_user:
            return None
        uid = reply.from_user.id
    elif (uid := _number(word, 1, 2**52 - 1)) is None:
        username = word.removeprefix("https://t.me/").removeprefix("@")
        if not username.isascii() or not username.replace("_", "").isalnum() or len(username) > 32:
            return None
        supposed_username = username.casefold()
        uid = await app.repo.user_by_username(username)
        if uid is None:
            return None
    user = await _member(bot, message.chat.id, uid)
    if user and (supposed_username is None or (user.username or "").casefold() == supposed_username):
        return user
    return None


def _pair(row: Marriage) -> str:
    return f"{mention(row.first_id, row.first_name)} ♥ {mention(row.second_id, row.second_name)}"


def _age(row: Marriage, now: int) -> str:
    minutes = max(0, now - row.started_at) // 60
    days, minutes = divmod(minutes, 1440)
    hours, minutes = divmod(minutes, 60)
    if days:
        return f"{days} дн. {hours} ч." if hours else f"{days} дн."
    if hours:
        return f"{hours} ч. {minutes} мин." if minutes else f"{hours} ч."
    return f"{minutes} мин." if minutes else "меньше минуты"


def _extension_units(tail: str) -> int | None:
    if not tail:
        return 1
    if tail.lower().endswith(("ч", "h")):
        hours = _number(tail[:-1].strip(), 12, 365 * 24)
        return hours // 12 if hours and hours % 12 == 0 else None
    days = _number(tail, 1, 365)
    return days * 2 if days else None


async def _rank(app: AppContext, gid: int, uid: int, action: str) -> bool:
    info = await app.perms.member(gid, uid, fresh=True)
    if not info or not info.is_member:
        return False
    current = app.ranks.resolve(info, await app.repo.get_rank(gid, uid))
    required = (
        Rank.OWNER
        if action == "marriage_reset"
        else await app.ranks.required(gid, "marriage_manage" if action in MANAGEMENT else "marriage")
    )
    return current >= required


async def _offer(app: AppContext, gid: int, actor: User, target: User) -> str:
    if actor.id == target.id:
        return "Выберите другого участника."
    if await app.repo.marriage_of(gid, actor.id) or await app.repo.marriage_of(gid, target.id):
        return "У одного из участников уже есть брак."
    key = ("marriage_offer", gid, actor.id)
    if app.confirmations.get(key):
        return "Подождите перед новым предложением."
    nonce = secrets.token_urlsafe(12)
    if app.marriage_offers.get((gid, target.id)):
        return "У участника уже есть предложение."
    app.confirmations.set(key, nonce, 30)
    app.marriage_offers.set((gid, target.id), (nonce, (actor.id, actor.full_name), (target.id, target.full_name)), 300)
    buttons = kb._kb(
        [
            [
                kb._btn("Принять", callback_data=f"wed:{nonce}:yes"),
                kb._btn("Отклонить", callback_data=f"wed:{nonce}:no"),
            ]
        ]
    )
    await app.gw.send_message(
        gid, f"{mention(actor.id, actor.full_name)} предлагает брак {mention(target.id, target.full_name)}.", buttons
    )
    return ""


async def _answer_offer(app: AppContext, gid: int, uid: int, yes: bool, nonce: str | None = None) -> str:
    key = (gid, uid)
    offer = app.marriage_offers.get(key)
    if not offer or (nonce is not None and offer[0] != nonce):
        return "Нет активного предложения."
    if not app.marriage_offers.consume(key, offer):
        return "Предложение уже обработано."
    if not yes:
        return "Предложение отклонено."
    _, first, second = offer
    if not await _rank(app, gid, uid, "marry") or not await _rank(app, gid, first[0], "marry"):
        return "Не удалось подтвердить брак."
    if not await app.repo.marry(gid, first, second):
        return "У одного из участников уже есть брак."
    return f"💍 {mention(first[0], first[1])} ♥ {mention(second[0], second[1])}"


async def _confirm(
    app: AppContext,
    gid: int,
    uid: int,
    action: str,
    title: str,
    *,
    days: int = 0,
    marriage_id: int | None = None,
) -> None:
    nonce = secrets.token_urlsafe(12)
    app.marriage_actions.set((gid, uid, nonce), (action, days, marriage_id), 120)
    await app.gw.send_ephemeral(
        gid,
        uid,
        title,
        kb._kb(
            [
                [
                    kb._btn("Подтвердить", callback_data=f"marriage:{nonce}:yes"),
                    kb._btn("Отмена", callback_data=f"marriage:{nonce}:no"),
                ]
            ]
        ),
    )


async def handle_marriage(message: Message, app: AppContext, bot: Bot, name: str, tail: str) -> None:
    actor, gid = message.from_user, message.chat.id
    group = await app.repo.get_group(gid)
    if not actor or actor.is_bot or message.sender_chat or not group or not owns_group(app, group):
        return
    if name == "detective":
        if not tail:
            await _offer_detective(app, bot, gid, actor.id)
        return
    if name not in ("my_marriage", "user_marriage", "marriages", "marriage_top", "wed_decline") and not await _rank(
        app, gid, actor.id, name
    ):
        await app.gw.send_ephemeral(gid, actor.id, "Недостаточно прав.")
        return

    if name == "marry":
        target = await _target(app, message, bot, tail)
        result = (
            await _offer(app, gid, actor, target) if target else "Ответьте участнику или укажите его @username или ID."
        )
    elif name in ("wed_accept", "wed_decline"):
        if tail:
            return
        result = await _answer_offer(app, gid, actor.id, name == "wed_accept")
    elif name in ("my_marriage", "user_marriage"):
        target = actor if name == "my_marriage" else await _target(app, message, bot, tail)
        row = await app.repo.marriage_of(gid, target.id) if target else None
        if row:
            expiry = datetime.fromtimestamp(row.expires_at, UTC).strftime("%d.%m.%Y %H:%M")
            result = f"💍 {_pair(row)}\nВ браке · {_age(row, app.repo.now())}\nДо {expiry} UTC"
        else:
            result = "Брака нет." if target else "Укажите участника."
    elif name in ("marriages", "marriage_top"):
        page = _number(tail, 1, 9999) if tail else 1
        rows = await app.repo.marriage_list(gid, page, top=name == "marriage_top") if page else []
        title = "Топ браков" if name == "marriage_top" else "Браки"
        now = app.repo.now()
        lines = [f"{i}. {_pair(row)} · {_age(row, now)}" for i, row in enumerate(rows, ((page or 1) - 1) * 10 + 1)]
        result = f"<b>{title} · {page}</b>\n" + "\n".join(lines) if lines else "На этой странице браков нет."
    elif name == "divorce":
        if tail:
            return
        row = await app.repo.marriage_of(gid, actor.id)
        if row:
            await _confirm(app, gid, actor.id, name, "Расторгнуть брак?", marriage_id=row.id)
            return
        result = "Брака нет."
    elif name == "marriage_extend":
        units = _extension_units(tail)
        row = await app.repo.marriage_of(gid, actor.id)
        if units and row:
            await _confirm(
                app,
                gid,
                actor.id,
                name,
                f"Продлить на {units * 12} ч. за {units} Luna?",
                days=units,
                marriage_id=row.id,
            )
            return
        result = "Укажите дни или часы, кратные 12." if row else "Брака нет."
    elif name == "marriage_price":
        result = "Продление · 12 ч. за 1 Luna."
    elif name == "marriage_auto":
        value = tail.casefold()
        if value in ("вкл", "выкл"):
            group = await app.repo.update_group(gid, marriage_auto=value == "вкл")
        result = (
            f"Авторазвод · {'включён' if group and group.marriage_auto else 'выключен'}."
            if not value or value in ("вкл", "выкл")
            else "Авторазвод браков вкл / выкл"
        )
    elif name in ("marriage_pair", "divorce_pair"):
        result = await _manage_pair(app, bot, message, name, tail)
    elif name == "marriage_left":
        page = _number(tail, 1, 9999) if tail else 1
        if not page:
            result = "Укажите номер страницы."
        else:
            await _confirm(app, gid, actor.id, name, f"Развести вышедших · страница {page}?", days=page)
            return
    elif name == "marriage_reset":
        if tail:
            return
        await _confirm(app, gid, actor.id, name, "Удалить все браки группы и их историю?")
        return
    else:
        return
    if result:
        await app.gw.send_message(gid, result)


async def _manage_pair(app: AppContext, bot: Bot, message: Message, name: str, tail: str) -> str:
    gid = message.chat.id
    parts = tail.split()
    if len(parts) != 2:
        return "Укажите двух участников по @username или ID."
    if name == "marriage_pair":
        first = await _target(app, message, bot, parts[0])
        second = await _target(app, message, bot, parts[1])
        if not first or not second or first.id == second.id:
            return "Укажите двух разных участников."
        ok = await app.repo.marry(gid, (first.id, first.full_name), (second.id, second.full_name), restore=False)
        return "Брак заключён." if ok else "У одного из участников уже есть брак."
    ids = []
    for part in parts:
        target_id = _number(part, 1, 2**52 - 1)
        if target_id is None:
            target = await _target(app, message, bot, part)
            target_id = target.id if target else None
        ids.append(target_id)
    first_id, second_id = ids
    row = await app.repo.marriage_of(gid, first_id) if first_id else None
    if not row or {row.first_id, row.second_id} != {first_id, second_id}:
        return "У этой пары нет брака."
    actor = message.from_user
    if actor:
        await _confirm(app, gid, actor.id, name, f"Расторгнуть брак?\n{_pair(row)}", marriage_id=row.id)
    return ""


async def _divorce_left(app: AppContext, bot: Bot, gid: int, page: int) -> int:
    count = 0
    for row in await app.repo.marriage_list(gid, page):
        for uid in (row.first_id, row.second_id):
            try:
                status = await bot.get_chat_member(gid, uid)
            except (TelegramAPIError, OSError):
                continue
            if not member_info_from(status).is_member:
                count += int(await app.repo.end_marriage(gid, row.id))
                break
    return count


@router.callback_query(F.data.regexp(r"^wed:[A-Za-z0-9_-]{16}:(yes|no)$"))
async def answer_offer(callback: CallbackQuery, app: AppContext) -> None:
    if not callback.message or not callback.data:
        return
    gid, uid = callback.message.chat.id, callback.from_user.id
    _, nonce, answer = callback.data.split(":")
    group = await app.repo.get_group(gid)
    if not group or not owns_group(app, group):
        await callback.answer("Группа отключена.")
        return
    result = await _answer_offer(app, gid, uid, answer == "yes", nonce)
    if result.startswith("💍") or result == "Предложение отклонено.":
        await callback.answer()
        await app.gw.edit_message(gid, callback.message.message_id, result)
    else:
        await callback.answer(result, show_alert=True)


@router.callback_query(F.data.regexp(r"^marriage:[A-Za-z0-9_-]{16}:(yes|no)$"))
async def confirm_action(callback: CallbackQuery, app: AppContext, bot: Bot) -> None:
    if not callback.message or not callback.data:
        return
    _, nonce, choice = callback.data.split(":")
    gid, uid = callback.message.chat.id, callback.from_user.id
    key = (gid, uid, nonce)
    pending = app.marriage_actions.get(key)
    if pending is None or not app.marriage_actions.consume(key, pending):
        await callback.answer("Подтверждение недоступно.")
        return
    name, days, marriage_id = pending
    group = await app.repo.get_group(gid)
    if not group or not owns_group(app, group) or not await _rank(app, gid, uid, name):
        await callback.answer("Недостаточно прав.", show_alert=True)
        return
    await callback.answer()
    if choice == "no":
        result = "Отменено."
    elif name == "marriage_reset":
        result = "Браки сброшены." if await app.repo.reset_marriages(gid) else "Группа отключена."
    elif name == "marriage_left":
        result = f"Расторгнуто · {await _divorce_left(app, bot, gid, days)}"
    elif name == "marriage_extend" and marriage_id is not None:
        result = await app.repo.extend_marriage(gid, uid, marriage_id, days, nonce)
    elif marriage_id is not None:
        result = "Брак расторгнут." if await app.repo.end_marriage(gid, marriage_id) else "Брак уже завершён."
    else:
        return
    if not await app.gw.edit_message(gid, callback.message.message_id, result):
        await app.gw.send_ephemeral(gid, uid, result)


async def _offer_detective(app: AppContext, bot: Bot, gid: int, uid: int) -> None:
    marriage = await app.repo.marriage_of(gid, uid)
    if not marriage:
        await app.gw.send_ephemeral(gid, uid, "Сначала нужен действующий брак.")
        return
    key = ("detective_offer", bot.id, uid)
    if app.confirmations.get(key):
        await app.gw.send_ephemeral(gid, uid, "Проверьте личные сообщения.")
        return
    nonce = secrets.token_urlsafe(12)
    app.confirmations.set(key, nonce, 30)
    app.detective_orders.set((uid, nonce), (gid, marriage.id), 120)
    markup = kb._kb(
        [
            [
                kb._btn("Проверить за 10 Luna", callback_data=f"detective:{nonce}:yes"),
                kb._btn("Отмена", callback_data=f"detective:{nonce}:no"),
            ]
        ]
    )
    try:
        await bot.send_message(
            uid,
            "🔎 Детектив\nПроверю другие действующие браки вашей пары в общих группах этого бота.",
            reply_markup=markup,
        )
    except (TelegramAPIError, OSError):
        app.confirmations.pop(key)
        app.detective_orders.pop((uid, nonce))
        await app.gw.send_ephemeral(
            gid,
            uid,
            "Запустите бота в личке и повторите команду.",
            kb.start_link(app.bot_username, "help", "Открыть бота"),
        )
        return
    await app.gw.send_ephemeral(gid, uid, "Подтверждение в личке.")


async def _detective_lines(app: AppContext, bot: Bot, uid: int, partner: int) -> list[str]:
    candidates = await app.repo.detective_marriages(partner, uid, app.gw.bot_id, is_main_bot(app))
    lines = []
    for start in range(0, len(candidates), 5):
        batch = candidates[start : start + 5]
        members = await asyncio.gather(*(_member(bot, row.group_id, uid) for row, _ in batch))
        for (row, title), member in zip(batch, members, strict=True):
            if member:
                name = row.second_name if row.first_id == partner else row.first_name
                other = row.second_id if row.first_id == partner else row.first_id
                lines.append(f"• {esc(title)} · {mention(other, name)} · {_age(row, app.repo.now())}")
    return lines


@router.callback_query(F.data.regexp(r"^detective:[A-Za-z0-9_-]{16}:(yes|no)$"))
async def confirm_detective(callback: CallbackQuery, app: AppContext, bot: Bot) -> None:
    if not callback.message or callback.message.chat.type != "private" or not callback.data:
        return
    _, nonce, answer = callback.data.split(":")
    uid = callback.from_user.id
    if callback.message.chat.id != uid:
        await callback.answer("Подтверждение недоступно.")
        return
    key = (uid, nonce)
    pending = app.detective_orders.get(key)
    if pending is None or not app.detective_orders.consume(key, pending):
        await callback.answer("Заказ уже закрыт.")
        return
    if answer == "no":
        await callback.answer("Отменено.")
        await app.gw.edit_message(uid, callback.message.message_id, "Проверка отменена.")
        return
    await callback.answer("Проверяю общие группы.")
    gid, marriage_id = pending
    group = await app.repo.get_group(gid)
    marriage = await app.repo.marriage_of(gid, uid)
    if (
        not group
        or not owns_group(app, group)
        or not marriage
        or marriage.id != marriage_id
        or not await _member(bot, gid, uid)
    ):
        await app.gw.edit_message(uid, callback.message.message_id, "Брак или группа недоступны.")
        return
    if await app.repo.luna_balance(uid) < DETECTIVE_PRICE:
        await app.gw.edit_message(uid, callback.message.message_id, "Недостаточно Luna.")
        return
    partner = marriage.second_id if marriage.first_id == uid else marriage.first_id
    lines = await _detective_lines(app, bot, uid, partner)
    current = await app.repo.marriage_of(gid, uid)
    if not current or current.id != marriage_id:
        await app.gw.edit_message(uid, callback.message.message_id, "Брак уже завершён.")
        return
    charge_id = f"detective:{nonce}"
    paid, duplicate = await app.repo.luna_debit_external(
        uid, DETECTIVE_PRICE, "detective_hold", "Проверка браков", external_id=charge_id
    )
    if not paid:
        text = "Заказ уже оплачен." if duplicate else "Недостаточно Luna."
        await app.gw.edit_message(uid, callback.message.message_id, text)
        return
    header = "<b>🔎 Детектив</b>\nБраки вашей пары в проверенных общих группах:"
    try:
        async with asyncio.timeout(45):
            if not lines:
                await bot.send_message(
                    uid, "<b>🔎 Детектив</b>\nДругих действующих браков в общих группах не найдено.", parse_mode="HTML"
                )
            else:
                for start in range(0, len(lines), 5):
                    await bot.send_message(uid, "\n".join([header, *lines[start : start + 5]]), parse_mode="HTML")
    except (TimeoutError, TelegramAPIError, OSError):
        await app.repo.finish_detective(charge_id, delivered=False)
        await app.gw.edit_message(uid, callback.message.message_id, "Отчёт не доставлен. 10 Luna возвращены.")
        return
    await app.repo.finish_detective(charge_id, delivered=True)
    await app.gw.edit_message(uid, callback.message.message_id, "Проверка завершена · 10 Luna.")


async def recover_detective_payments(repo: Repository) -> None:
    while True:
        try:
            await repo.refund_expired_detectives()
        except SQLAlchemyError as exc:
            log.warning("event=detective_recovery_failed error=%s", type(exc).__name__)
        await asyncio.sleep(60)
