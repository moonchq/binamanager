"""Распознавание команд перед маршрутизацией. Права остаются у обработчиков."""

import secrets

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import Message, TelegramObject

from .. import commands
from .. import keyboards as kb
from ..context import AppContext
from ..rich import esc
from ..services.moderation import MOD_ACTIONS
from ..services.ranks import TITLES
from ..telegram_gateway import ChatUnavailable
from .chat_management import CHAT_COMMANDS, manage_chat
from .common import can_configure, owns_group
from .duels import duel_group_profile, start_duel
from .marriages import MARRIAGE_COMMANDS, handle_marriage

router = Router(name="commands")
PANELS = {"subscription": "settings", "antispam": "spam", "antilink": "spam", "captcha": "flood", "antiflood": "flood"}
BARE = frozenset((*MOD_ACTIONS, "ping", "link", "settings", "rights", "all"))
LEGACY_HEADS = {word.split()[0] for word, spec in commands.INDEX.items() if spec.name in {"ping", "link", "all"}} | {
    "@all",
    "@алл",
    "@все",
    "@everyone",
}
QUOTED = {"code", "pre", "blockquote", "expandable_blockquote", "url", "text_link"}


async def normalize(handler, event: TelegramObject, data):
    from .group import group_message

    if not isinstance(event, Message):
        return await handler(event, data)
    app = data.get("app")
    private = event.chat.type == "private"
    text = event.text or event.caption
    user = event.from_user
    if text and user and user.is_bot and not event.sender_chat:
        return
    if (
        not app
        or not text
        or event.sender_chat
        or not user
        or (not private and event.chat.type not in ("group", "supergroup"))
    ):
        return await handler(event, data)
    if not private and event.text and text.lstrip().startswith(","):
        from ..services.owner_access import is_panel_owner
        from .owner_ops import delegated

        if is_panel_owner(app, user.id, data["bot"].id):
            return await delegated(event, app, data["bot"])
    match = commands.match(text, app.bot_username)
    if not match:
        if private:
            return await handler(event, data)
        # Только старые формы «пинг!» и @all требуют дополнительных фильтров.
        head = text.lstrip().partition(" ")[0].split(maxsplit=1)
        if not head:
            return await group_message(event, app)
        prefix = head[0][0] if head[0][0] in "/!." else ""
        legacy = head[0].removeprefix(prefix).casefold().rstrip("!.?")
        if legacy not in LEGACY_HEADS or "@" in legacy.lstrip("@"):
            return await group_message(event, app)
        group = await app.repo.get_group(event.chat.id)
        if group and (
            (not prefix and not group.bare_commands) or (prefix in ("!", ".") and prefix not in group.command_prefixes)
        ):
            return await group_message(event, app)
        if any(
            e.type in QUOTED and e.offset <= len(text) - len(text.lstrip())
            for e in event.entities or event.caption_entities or ()
        ):
            return await group_message(event, app)
        return await handler(event, data)
    spec, prefix, word, hint, tail = match
    name = spec.name
    if spec.owner_only:
        return await handler(event, data)
    if not private:
        group = await app.repo.get_group(event.chat.id)
        if not owns_group(app, group):
            return
        if group and (
            (prefix in ("!", ".") and prefix not in group.command_prefixes) or (not prefix and not group.bare_commands)
        ):
            return await group_message(event, app)
        if any(
            e.type in QUOTED and e.offset <= len(text) - len(text.lstrip())
            for e in (event.entities or event.caption_entities or ())
        ):
            return await group_message(event, app)
        if name == "all" and word in ("все", "всем") and tail.casefold().startswith("сюда!"):
            return await handler(event, data)
        if (
            not prefix
            and not hint
            and (
                (
                    name not in BARE
                    and name != "duel"
                    and name not in CHAT_COMMANDS
                    and name not in MARRIAGE_COMMANDS
                    and not (word == "подробнее" and tail)
                )
                or word in commands.EXPLICIT_ONLY
                or (name == "settings" and tail)
            )
        ):
            return await group_message(event, app)
    if name == "all" and word in commands.ALL_OPTOUT_ALIASES:
        if private:
            return await handler(event, data)
        if prefix or word in commands.ALL_OPTOUT_BARE:
            return await handler(event, data)
        return await group_message(event, app)
    if private and name == "cancel" and not hint and not tail:
        from .private import cancel

        return await cancel(event, app, data["state"])
    if not private and not hint and word == "подробнее" and tail.casefold().startswith("пк "):
        from .perms import permission_detail

        return await permission_detail(event, app, tail.split()[1:])
    if not private and prefix and not hint and not tail and name == "me":
        return await duel_group_profile(event, app)
    if not private and not hint and event.text and name == "duel":
        return await start_duel(event, app, data["bot"], tail)
    if not private and not hint and event.text and name in MARRIAGE_COMMANDS:
        return await handle_marriage(event, app, data["bot"], name, tail)
    if not private and not hint and event.text and name in CHAT_COMMANDS:
        return await manage_chat(event, app, data["bot"], name, tail)
    if not prefix and not hint and not (name == "help" and word == "подробнее" and tail):
        if (
            not private
            and name in MOD_ACTIONS
            and tail.casefold().startswith(("это ", "какой-то ", "какая-то ", "слишком "))
        ):
            return await group_message(event, app)
        return await handler(event, data)
    if hint and name in {"link", "ping"} and not prefix:
        return await handler(event, data)
    if hint and name not in MOD_ACTIONS:
        return await app.gw.send_message(event.chat.id, commands.card(spec))
    if private and name in ("cancel", "menu"):
        from .private import _welcome, cancel

        if name == "cancel":
            return await cancel(event, app, data["state"])
        await data["state"].clear()
        return await _welcome(app, user.id)
    if name in MOD_ACTIONS or (private and spec.scope == "group") or (not private and spec.scope == "private"):
        return await handler(event, data)
    if event.caption and name != "all":
        return await handler(event, data)
    canonical = {"menu": "start", "balance": "buy"}.get(name, name)
    field = "text" if event.text else "caption"
    event = event.model_copy(update={field: "/" + canonical + (" " + tail if tail else "")})
    return await handler(event, data)


@router.message(Command("id"))
async def show_id(message: Message, app: AppContext):
    if message.from_user and not message.sender_chat:
        await app.gw.send_message(
            message.chat.id, f"Ваш ID <code>{message.from_user.id}</code>\nЧат <code>{message.chat.id}</code>"
        )


@router.message(F.chat.type.in_({"group", "supergroup"}), Command("info", "trustlist", "stopall", *PANELS))
async def shortcut(message: Message, app: AppContext, command):
    gid = message.chat.id
    actor = message.from_user
    group = await app.repo.get_group(gid)
    if not actor or actor.is_bot or message.sender_chat or not group or not owns_group(app, group):
        return
    name = command.command
    if name == "stopall":
        if await app.ranks.allowed(gid, actor.id, "all") or app.mentions.initiator(gid) == actor.id:
            stopped = app.mentions.stop(gid)
            await app.gw.send_ephemeral(gid, actor.id, "Останавливаю призыв." if stopped else "Нет активного призыва.")
        return
    if name in PANELS:
        if await can_configure(app, gid, actor.id):
            url = f"https://t.me/{app.bot_username}?start=screen_{PANELS[name]}_{gid}"
            await app.gw.send_ephemeral(
                gid, actor.id, "Продолжите в личных сообщениях.", kb._kb([[kb._btn("Настроить", url=url)]])
            )
        return
    if name == "trustlist":
        if await app.ranks.allowed(gid, actor.id, "trust"):
            ids = await app.repo.trusted_ids(gid)
            await app.gw.send_ephemeral(
                gid, actor.id, "Доверенные · первые 30\n" + ("\n".join(map(str, ids)) or "Пока никого нет.")
            )
        return
    reply = message.reply_to_message
    user = reply.from_user if reply and not reply.sender_chat else actor
    if reply and reply.sender_chat:
        return
    if user is None or not await app.ranks.allowed(gid, actor.id, "rank"):
        return
    rank = await app.ranks.of(gid, user.id, fresh=True)
    lines = [f"<b>{esc(user.full_name)}</b>", f"ID <code>{user.id}</code>", f"Ранг в Bina · {TITLES[rank]}"]
    if user.id == actor.id or await app.ranks.allowed(gid, actor.id, "warn"):
        warns = await app.repo.active_warns(gid, user.id, app.repo.now())
        lines.append(f"Предупреждения · {len(warns)} из {group.warn_limit}")
    from ..services.ranks import can_act_on

    actor_rank = await app.ranks.of(gid, actor.id, fresh=True)
    keyboard = None
    if user.id != actor.id and not user.is_bot and can_act_on(actor_rank, rank):
        allowed = [action for action in ACTIONS if actor_rank >= await app.ranks.required(gid, action)]
        if allowed:
            nonce = secrets.token_urlsafe(9)
            app.member_actions.set(nonce, (gid, actor.id, user.id, user.full_name, allowed, "", 0, ""), 180)
            buttons = [kb._btn(ACTIONS[a], callback_data=f"member:{nonce}:{a}") for a in allowed]
            keyboard = kb._kb([buttons[i : i + 2] for i in range(0, len(buttons), 2)])
    await app.gw.send_ephemeral(gid, actor.id, "\n".join(lines), keyboard)


@router.callback_query(F.data == "sub:check")
async def check_subscription(cb, app: AppContext):
    if not cb.message or cb.message.chat.type not in ("group", "supergroup"):
        await cb.answer("Откройте группу заново.")
        return
    gid, uid = cb.message.chat.id, cb.from_user.id
    group = await app.repo.get_group(gid)
    if not group or not owns_group(app, group) or not group.sub_enabled:
        await cb.answer("Проверка отключена.")
        return
    try:
        resources = await app.repo.list_resources(gid)
        if not resources:
            await cb.answer("Для проверки нет ресурсов.")
            return
        for resource in resources:
            app.subs.invalidate(resource.chat_id, uid)
            if not (await app.gw.get_member(resource.chat_id, uid)).is_member:
                await cb.answer("Подпишитесь на все указанные ресурсы.", show_alert=True)
                return
    except ChatUnavailable:
        await cb.answer("Сейчас проверить подписку не удалось. Попробуйте позже.", show_alert=True)
        return
    await cb.answer("Подписка подтверждена.")


ACTIONS = {"warn": "Предупредить", "mute": "Мут", "ban": "Бан", "kick": "Кик"}
TIMES = {"5м": 300, "15м": 900, "30м": 1800, "1ч": 3600, "6ч": 21600, "1д": 86400}
REASONS = ("Без причины", "Спам", "Флуд", "Реклама")


@router.callback_query(F.data.startswith("member:"))
async def member_action(cb, app: AppContext):
    from ..services.moderation import ModCommand, format_duration
    from ..services.ranks import can_act_on
    from .moderation import apply_action

    _, nonce, choice = cb.data.split(":", 2)
    item = app.member_actions.get(nonce)
    if not item or not cb.message or item[:2] != (cb.message.chat.id, cb.from_user.id):
        await cb.answer("Откройте карточку заново командой !кто.", show_alert=True)
        return
    gid, actor, target, name, allowed, action, seconds, reason = item
    app.member_actions.pop(nonce)
    if choice == "cancel":
        await cb.answer("Отменено.")
        await app.gw.edit_message(gid, cb.message.message_id, "Отменено.")
        return
    if not action and choice in allowed:
        action = choice
    elif action == "mute" and not seconds and choice in TIMES:
        seconds = TIMES[choice]
    elif action and not reason and choice in REASONS and (action != "mute" or seconds):
        reason = choice
    elif not (choice == "confirm" and action and reason):
        await cb.answer("Выбор устарел.")
        return
    group = await app.repo.get_group(gid)
    rank = await app.ranks.of(gid, actor, fresh=True)
    if (
        not group
        or not owns_group(app, group)
        or rank < await app.ranks.required(gid, action)
        or not can_act_on(rank, await app.ranks.of(gid, target, fresh=True))
    ):
        await cb.answer("Проверьте права и ранг участника.", show_alert=True)
        return
    if choice == "confirm":
        await cb.answer()
        await app.gw.edit_message(gid, cb.message.message_id, "Выбор принят.")
        cmd = ModCommand(action, True, duration=seconds or None, reason="" if reason == REASONS[0] else reason)
        await apply_action(app, cb.message.model_copy(update={"from_user": cb.from_user}), cmd, rank, (target, name))
        return
    token = secrets.token_urlsafe(9)
    app.member_actions.set(token, (gid, actor, target, name, allowed, action, seconds, reason), 180)
    title = f"<b>{ACTIONS[action]} · {esc(name)}</b>"
    if seconds:
        title += " " + format_duration(seconds)
    if action == "ban":
        title += " навсегда"
    if reason:
        title += "\n" + reason
        options = [("Подтвердить", "confirm")]
    elif action == "mute" and not seconds:
        title += "\nВыберите срок"
        options = [(label, label) for label in TIMES]
    else:
        title += "\nВыберите причину"
        options = [(label, label) for label in REASONS]
    buttons = [kb._btn(label, callback_data=f"member:{token}:{key}") for label, key in options]
    rows = [buttons[i : i + 2] for i in range(0, len(buttons), 2)]
    rows.append([kb._btn("Отмена", callback_data=f"member:{token}:cancel")])
    await cb.answer()
    if not await app.gw.edit_message(gid, cb.message.message_id, title, kb._kb(rows)):
        await app.gw.send_ephemeral(gid, actor, title, kb._kb(rows))
