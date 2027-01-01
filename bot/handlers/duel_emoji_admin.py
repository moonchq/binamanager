"""Проверка и настройка ID премиум-эмодзи владельцем Bina."""

from __future__ import annotations

import json
import re

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandObject, Filter
from aiogram.types import Message

from ..context import AppContext
from ..duel_emojis import GLYPHS, KEY, DuelIcons, base_emoji
from ..rich import esc, send_html

router = Router(name="duel_emoji_admin")
_PACK = re.compile(r"[A-Za-z0-9_]{1,64}")


def _ids(message: Message) -> list[str]:
    entities = (*(message.entities or ()), *(message.caption_entities or ()))
    ids = [entity.custom_emoji_id for entity in entities if entity.custom_emoji_id]
    if message.sticker and message.sticker.custom_emoji_id:
        ids.append(message.sticker.custom_emoji_id)
    return list(dict.fromkeys(ids))


def _preview(icons: DuelIcons) -> str:
    return (
        f"<h4>{icons.text('duel')} Эмодзи дуэли</h4>"
        f"<p>{icons.text('challenge')} Вызов · {icons.text('blast')} Выстрел · {icons.text('win')} Победа</p>"
        f"<p>{icons.text('loss')} Поражение · {icons.text('clock')} Время вышло</p>"
        + "".join(
            f"<p>{icons.text(key)} <code>{esc(icons.ids[key])}</code></p>" for key in GLYPHS if icons.ids.get(key)
        )
    )


class WaitingEmoji(Filter):
    async def __call__(self, message: Message, app: AppContext) -> bool:
        user = message.from_user
        return bool(
            user
            and not user.is_bot
            and message.chat.type == "private"
            and app.perms.is_owner(user.id)
            and app.confirmations.get(("emojiid", user.id))
            and _ids(message)
        )


@router.message(F.chat.type == "private", Command("emojiid"))
async def emoji_id(message: Message, command: CommandObject, app: AppContext, bot: Bot) -> None:
    user = message.from_user
    if not user or user.is_bot or not app.perms.is_owner(user.id):
        return
    ids = _ids(message)
    if ids:
        await message.answer("\n".join(f"<code>{esc(value)}</code>" for value in ids), parse_mode="HTML")
        return
    args = (command.args or "").split()
    if args == ["preview"]:
        await send_html(bot, message.chat.id, _preview(await app.duels.icons()))
        return
    if len(args) in range(2, 7) and args[0] in ("pack", "save"):
        packs = [item.removeprefix("https://t.me/addemoji/") for item in args[1:]]
        if any(not _PACK.fullmatch(name) for name in packs):
            await message.answer("Укажите имя или ссылку t.me/addemoji на набор.")
            return
        chosen: dict[str, str] = {}
        # Порядок ссылок определяет приоритет, сравнение идёт по базовому emoji Telegram.
        by_glyph = {base_emoji(glyph): key for key, glyph in GLYPHS.items()}
        for name in packs:
            try:
                pack = await bot.get_sticker_set(name)
            except (TelegramAPIError, OSError):
                await message.answer(f"Набор {esc(name)} недоступен.", parse_mode="HTML")
                return
            for sticker in pack.stickers:
                key = by_glyph.get(base_emoji(sticker.emoji or ""))
                if key and sticker.custom_emoji_id:
                    chosen.setdefault(key, sticker.custom_emoji_id)
        if not chosen:
            await message.answer("В наборах нет подходящих кастомных эмодзи.")
            return
        current = await app.duels.icons()
        merged = json.dumps({**current.ids, **chosen})
        if args[0] == "save":
            await app.repo.kv_set(KEY, merged)
        await send_html(bot, message.chat.id, _preview(DuelIcons(merged)))
        return
    app.confirmations.set(("emojiid", user.id), "waiting", 300)
    await message.answer(
        "Пришлите кастомные эмодзи.\n"
        "/emojiid preview — текущий вид.\n"
        "/emojiid pack Набор — проверить набор.\n"
        "/emojiid save Набор — применить."
    )


@router.message(WaitingEmoji())
async def received_emoji(message: Message, app: AppContext) -> None:
    if message.from_user:
        app.confirmations.pop(("emojiid", message.from_user.id))
    await message.answer("\n".join(f"<code>{esc(value)}</code>" for value in _ids(message)), parse_mode="HTML")
