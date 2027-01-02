"""Каталог текстов бота: что написать → что бот ответит.

    python tools/texts_catalog.py > docs/texts.md

Не выдумывает тексты: прогоняет настоящего бота по сценариям на имитации
Telegram (как в тестах) и записывает его ответы. После правки текстов —
запустите снова."""

from __future__ import annotations

import asyncio
import datetime as dt
import html
import re
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from aiogram import Bot
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.methods import (
    AnswerCallbackQuery,
    CreateInvoiceLink,
    DeleteMessage,
    EditMessageText,
    SendDocument,
    SendMessage,
    SendRichMessage,
)
from aiogram.types import (
    CallbackQuery,
    Chat,
    ChatMemberLeft,
    ChatMemberMember,
    ChatMemberUpdated,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    ReplyKeyboardMarkup,
    Update,
    User,
)

from bot import keyboards, texts
from bot.context import build_context
from bot.database import create_engine, make_sessionmaker
from bot.repository import Repository
from bot.services.botmanager import BOT_PRICE, BotInfo
from bot.services.ranks import Rank
from bot.services.stars import StarPayments
from bot.telegram_gateway import AiogramGateway
from tests.test_e2e import BOT_ID, CHANNEL, DP, FakeSession

GROUP, GROUP2, LOG_CHAT = -100111, -100222, -100999
OWNER, ADMIN, MOD, USER, NEWBIE, OLYA, KOLYA, ADMIN2, FLOODER = (7000000001, 1, 21, 42, 77, 55, 66, 5, 88)
NAMES = {
    OWNER: "Владелец",
    ADMIN: "Админ",
    MOD: "Петя",
    USER: "Вася",
    NEWBIE: "Новичок",
    OLYA: "Олег",
    KOLYA: "Коля",
    ADMIN2: "Админ2",
    FLOODER: "Флудер",
}
WHO = {
    OWNER: "владелец бота",
    ADMIN: "создатель группы",
    MOD: "модератор",
    USER: "участник",
    NEWBIE: "новичок без подписки",
    FLOODER: "участник",
}


# ---------- HTML бота → читаемый Markdown ----------
def plain(text: str) -> str:
    t = re.sub(r"<tg-emoji[^>]*>(.*?)</tg-emoji>", r"\1", text, flags=re.DOTALL)
    t = re.sub(r"<br\s*/?>", "\n", t)
    t = re.sub(r"<h\d[^>]*>(.*?)</h\d>", r"**\1**\n", t, flags=re.DOTALL)
    t = re.sub(
        r"<tr>(.*?)</tr>",
        lambda m: (
            " — ".join(
                c.strip() for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", m.group(1), flags=re.DOTALL) if c.strip()
            )
            + "\n"
        ),
        t,
        flags=re.DOTALL,
    )
    t = re.sub(r"<li>", "• ", t)
    t = re.sub(r"</li>|</p>|</ul>|</ol>|</table>|</blockquote>", "\n", t)
    t = re.sub(r"<footer>(.*?)</footer>", r"\n_\1_", t, flags=re.DOTALL)
    t = re.sub(r"</?(b|strong)>", "**", t)
    t = re.sub(r"</?(i|em)>", "_", t)
    t = re.sub(r"</?code>", "`", t)
    t = re.sub(r"<a [^>]*>(.*?)</a>", r"\1", t, flags=re.DOTALL)
    t = re.sub(r"<[^>]+>", "", t)
    t = html.unescape(t)
    t = t.replace("****", "")
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def buttons(markup) -> str:
    if isinstance(markup, InlineKeyboardMarkup):
        rows = markup.inline_keyboard
    elif isinstance(markup, ReplyKeyboardMarkup):
        rows = markup.keyboard
    else:
        return ""
    return "  ".join(f"[{b.text}]" for row in rows for b in row)


def quote(text: str) -> str:
    return "\n".join("> " + line if line else ">" for line in text.split("\n"))


# ---------- сценарии ----------
class Catalog:
    def __init__(self, session: FakeSession, bot: Bot, app) -> None:
        self.session, self.bot, self.app = session, bot, app
        self.out: list[str] = []
        self.mid = 1000
        self.uid = 0
        self.last_bot_message: dict[int, int] = {}

    def section(self, title: str, intro: str = "") -> None:
        self.out.append(f"\n## {title}\n")
        if intro:
            self.out.append(intro + "\n")

    def _where(self, chat_id: int, ephemeral_for: int | None = None) -> str:
        if ephemeral_for is not None:
            return f"в группе, видит только {NAMES.get(ephemeral_for, ephemeral_for)}"
        if chat_id == GROUP:
            return "в группе"
        if chat_id == GROUP2:
            return "в новой группе"
        if chat_id < 0:
            return "в журнале (канал)"
        return f"в личке ({NAMES.get(chat_id, chat_id)})"

    def _collect(self, start: int) -> list[str]:
        lines = []
        for call in self.session.calls[start:]:
            if isinstance(call, SendRichMessage):
                body, where = call.rich_message.html, self._where(call.chat_id)
            elif isinstance(call, SendMessage):
                eph = call.ephemeral_message_parameters
                body = call.text
                where = self._where(call.chat_id, eph.receiver_user_id if eph else None)
            elif isinstance(call, EditMessageText):
                body = call.text or (call.rich_message.html if call.rich_message else "")
                where = f"{self._where(call.chat_id)}: сообщение бота заменяется"
            elif isinstance(call, SendDocument):
                body, where = f"📎 файл · {call.caption or ''}", self._where(call.chat_id)
            elif isinstance(call, CreateInvoiceLink):
                prices = ", ".join(f"{p.label} — {p.amount} ⭐" for p in call.prices)
                body = f"Счёт Telegram Stars: {call.title} · {prices}"
                where = "счёт основного бота"
            elif isinstance(call, AnswerCallbackQuery):
                if not call.text:
                    continue
                body = call.text
                where = "всплывающее окно" if call.show_alert else "подсказка вверху экрана"
            elif isinstance(call, DeleteMessage):
                lines.append(f"*Бот удаляет сообщение ({self._where(call.chat_id)}).*\n")
                continue
            else:
                continue
            markup = getattr(call, "reply_markup", None)
            kb = buttons(markup)
            lines.append(f"*Бот — {where}:*\n\n{quote(plain(body))}" + (f"\n>\n> Кнопки: {kb}" if kb else "") + "\n")
        return lines

    async def _feed(self, update: dict) -> None:
        self.uid += 1
        await DP.feed_update(self.bot, Update(update_id=self.uid, **update), app=self.app)

    def _msg(self, chat_id: int, user: int, text: str, reply: Message | None = None) -> Message:
        self.mid += 1
        private = chat_id > 0
        return Message(
            message_id=self.mid,
            date=dt.datetime.now(),
            chat=Chat(id=chat_id, type="private" if private else "supergroup", title=None if private else "Моя группа"),
            from_user=User(id=user, is_bot=False, first_name=NAMES.get(user, "Участник")),
            text=text,
            reply_to_message=reply,
        )

    def victim(self, user: int, text: str = "купи крипту, пиши в лс") -> Message:
        self.mid += 1
        return Message(
            message_id=self.mid,
            date=dt.datetime.now(),
            chat=Chat(id=GROUP, type="supergroup", title="Моя группа"),
            from_user=User(id=user, is_bot=False, first_name=NAMES[user]),
            text=text,
        )

    async def say(
        self,
        title: str,
        user: int,
        text: str,
        *,
        chat: int | None = None,
        reply_to: int | None = None,
        note: str = "",
        record: bool = True,
    ) -> None:
        chat = GROUP if chat is None else chat
        reply = self.victim(reply_to) if reply_to else None
        start = len(self.session.calls)
        await self._feed({"message": self._msg(chat, user, text, reply)})
        if not record:
            return
        place = "в группе" if chat == GROUP else "в личке с ботом"
        target = f", в ответ на сообщение ({NAMES[reply_to]})" if reply_to else ""
        who = WHO.get(user, NAMES.get(user, ""))
        self.out.append(f"### {title}\n")
        self.out.append(f"**Пишет {NAMES[user]}** ({who}) {place}{target}: `{text}`\n")
        if note:
            self.out.append(f"_{note}_\n")
        lines = self._collect(start)
        self.out.extend(lines or ["*Бот ничего не отвечает.*\n"])

    async def bot_post(self, title: str, text: str, *, button: tuple[str, str] | None = None) -> None:
        """Сообщение другого бота в группе."""
        start = len(self.session.calls)
        self.mid += 1
        markup = (
            InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=button[0], url=button[1])]])
            if button
            else None
        )
        await self._feed(
            {
                "message": Message(
                    message_id=self.mid,
                    date=dt.datetime.now(),
                    chat=Chat(id=GROUP, type="supergroup", title="Моя группа"),
                    from_user=User(id=5550001, is_bot=True, first_name="GameBot", username="game_bot"),
                    text=text,
                    reply_markup=markup,
                )
            }
        )
        self.out.append(f"### {title}\n")
        shown = text + (f" [кнопка «{button[0]}» → {button[1]}]" if button else "")
        self.out.append(f"**Бот @game_bot пишет в группе:** `{shown}`\n")
        lines = self._collect(start)
        self.out.extend(lines or ["*Сообщение остаётся, бот ничего не пишет.*\n"])

    async def bot_added(self, title: str, chat: int, by: int) -> None:
        """Кто-то добавил бота в группу (событие my_chat_member)."""
        start = len(self.session.calls)
        me = User(id=BOT_ID, is_bot=True, first_name="Bina")
        await self._feed(
            {
                "my_chat_member": ChatMemberUpdated(
                    chat=Chat(id=chat, type="supergroup", title="Новая группа"),
                    from_user=User(id=by, is_bot=False, first_name=NAMES[by]),
                    date=dt.datetime.now(),
                    old_chat_member=ChatMemberLeft(user=me),
                    new_chat_member=ChatMemberMember(user=me),
                )
            }
        )
        self.out.append(f"### {title}\n")
        self.out.append(f"**{NAMES[by]} ({WHO.get(by, 'администратор')}) добавляет бота в группу.**\n")
        self.out.extend(self._collect(start) or ["*Бот ничего не отвечает.*\n"])

    async def press(self, title: str, user: int, data: str, *, chat: int, text: str = "…") -> None:
        start = len(self.session.calls)
        self.mid += 1
        message = Message(
            message_id=self.mid,
            date=dt.datetime.now(),
            chat=Chat(id=chat, type="private" if chat > 0 else "supergroup", title="Моя группа"),
            text=text,
        )
        await self._feed(
            {
                "callback_query": CallbackQuery(
                    id=f"q{self.mid}",
                    from_user=User(id=user, is_bot=False, first_name=NAMES[user]),
                    chat_instance="c",
                    data=data,
                    message=message,
                )
            }
        )
        self.out.append(f"### {title}\n")
        self.out.append(f"**{NAMES[user]} нажимает кнопку.**\n")
        self.out.extend(self._collect(start) or ["*Бот ничего не отвечает.*\n"])


async def run() -> str:
    workdir = tempfile.TemporaryDirectory()
    tmp = Path(workdir.name)
    session = FakeSession()
    bot = Bot("123456:TEST", session=session)
    engine = await create_engine(f"sqlite+aiosqlite:///{tmp / 'bot.db'}")
    repo = Repository(make_sessionmaker(engine))
    app = build_context(repo, AiogramGateway(bot, BOT_ID, "binaupbot"), dev_id=OWNER, owner_ids=frozenset({OWNER}))
    app.panel_owner_id, app.panel_bot_id = OWNER, bot.id
    app.stars = StarPayments(repo, bot)
    app.help_url = "https://telegra.ph/Spravka-binaupbot-12-07"
    app.db_path = tmp / "bot.db"
    DP.fsm.storage = MemoryStorage()
    st = session.statuses
    st.update(
        {
            (GROUP, BOT_ID): "creator",
            (GROUP, ADMIN): "creator",
            (CHANNEL, BOT_ID): "creator",
            (GROUP, ADMIN2): "administrator",
        }
    )
    for u in (OWNER, ADMIN, MOD, USER, OLYA, KOLYA, ADMIN2, FLOODER):
        st[(CHANNEL, u)] = "member"
    await repo.register_group(GROUP, "Моя группа")
    await repo.add_resource(GROUP, CHANNEL, "channel", "Мой канал", "https://t.me/mychannel", ADMIN)
    await repo.set_rank(GROUP, MOD, Rank.MODERATOR, ADMIN, name="Петя")
    for u in (ADMIN, MOD, OWNER):
        await repo.mark_started(u)
    real_list = session.make_request

    async def named_request(bot_, method, timeout=None):  # имена админов вместо «u1»
        result = await real_list(bot_, method, timeout)
        if type(method).__name__ == "GetChatAdministrators":
            result = [
                m.model_copy(
                    update={"user": m.user.model_copy(update={"first_name": NAMES.get(m.user.id, m.user.first_name)})}
                )
                for m in result
            ]
        return result

    session.make_request = named_request
    c = Catalog(session, bot, app)

    c.out.append("# Тексты бота: что написать → что ответит\n")
    c.out.append(
        "Собрано автоматически: настоящий бот прогнан по сценариям на имитации Telegram "
        "(`python tools/texts_catalog.py > docs/texts.md`). Имена — для примера: «Вася» — участник, "
        "«Петя» — модератор, «Админ» — создатель группы. Обычный шрифт — то, что видно в Telegram; "
        "премиум-эмодзи показаны обычными.\n"
    )
    c.out.append(
        "Команды в группе работают и со знаком `/` (`/mute`), и словами (`мут`), "
        "в начале можно ставить `!` или `.`. Ошибки («кому?», «не хватает ранга») исчезают через 20 секунд, "
        "остальные ответы остаются.\n"
    )

    # --- описание
    import random

    app.captcha._rng = random.Random(42)
    c.section("Описание бота", "Видно в профиле бота и в пустом чате с ним.")
    c.out.append(f"**Короткое описание (профиль, поиск):**\n\n{quote(texts.BOT_SHORT_DESCRIPTION)}\n")
    c.out.append(f"**Описание (пустой чат — «Что умеет этот бот?»):**\n\n{quote(texts.BOT_DESCRIPTION)}\n")

    # --- личка
    c.section("Личка с ботом")
    await c.say("Начало", USER, "/start", chat=USER)
    await c.say("Справка", USER, "/help", chat=USER)
    await c.say("Поиск по справке в любом чате", USER, "/start help_inline", chat=USER)
    guide_url, app.help_url = app.help_url, None
    await c.say("Справка без Telegraph", USER, "/help", chat=USER)
    app.help_url = guide_url
    await c.press("Содержание справки", USER, "help:menu", chat=USER)
    await c.press("Быстрый поиск", USER, "help:search", chat=USER)
    await c.say("Поиск из содержания", USER, "как подключить", chat=USER)
    await c.say("Поиск по справке", USER, "помощь мут", chat=USER)
    await c.say("Подсказка по команде", USER, "бан?", chat=USER)
    await c.say("Мои группы — панель настроек", ADMIN, "/setup", chat=ADMIN)
    await c.say("Состояние защиты", ADMIN, "/status", chat=ADMIN)

    c.section("Каталог и профиль")
    await c.press("Каталог", USER, "catalog:0", chat=USER)
    await c.press("Команда", USER, "command:mute", chat=USER)
    await c.press("Алиасы", USER, "aliases:mute", chat=USER)
    await c.say("Профиль", USER, "/me", chat=USER)
    c.section("Мультибот")
    await c.say("Мои боты", USER, "/multibot", chat=USER)
    await c.press("Как подключить бота", USER, "mb:new", chat=USER)
    await c.press("Тарифы", USER, "mb:add", chat=USER)
    await repo.luna_credit(KOLYA, BOT_PRICE + 100, "test")
    await c.press("Выбор тарифа", KOLYA, "mb:plan:m1", chat=KOLYA)
    await c.press("Отмена", KOLYA, "mb:cancel", chat=KOLYA)
    c.section(
        "Подключение с достаточным балансом",
        "Примеры экранов на тестовых данных. Запросы к BotFather и платежи не выполняются.",
    )
    info = BotInfo(123456789, "ExampleBot", "Пример")
    balance = BOT_PRICE + 100
    for label, body, markup in (
        ("Ошибка проверки", texts.bot_token_invalid(texts.MB_RT_TOKEN_REJECTED), None),
        ("Подтверждение", texts.bot_confirm(info, BOT_PRICE, balance), keyboards.bot_confirm_kb("example", BOT_PRICE)),
        ("Подключённый бот", texts.bot_created(info, balance - BOT_PRICE, BOT_PRICE), keyboards.bot_created_kb(1)),
        ("Успешная оплата Stars", texts.luna_paid(100, 100), keyboards.luna_menu()),
    ):
        c.out.append(f"### {label}\n")
        c.out.append(quote(plain(body)) + "\n")
        if markup:
            c.out.append(quote("Кнопки: " + buttons(markup)) + "\n")
    c.section("Группы и напоминания персонального бота")
    personal = await repo.create_personal_bot(KOLYA, "fixture", "Пример", "ExampleBot", "fixture", info.id)
    await repo.add_bot_group(personal.id, GROUP, GROUP, "Моя группа")
    await c.press("Группы персонального бота", KOLYA, f"mb:groups:{personal.id}:0", chat=KOLYA)
    for days in (3, 2, 1):
        c.out.append(quote(plain(texts.bot_subscription_reminder(info.username, days))) + "\n")
    await repo.delete_personal_bot(personal.id, KOLYA)
    c.section("Владелец Bina")
    await c.say("Закрытая панель", OWNER, "/a", chat=OWNER)
    c.section("Luna — покупка за Telegram Stars", "Luna покупается только в личке с ботом.")
    await c.press("Кнопка «Luna» в личном кабинете", USER, "luna:home", chat=USER)
    await c.press("Кнопка «Купить Luna»", USER, "luna:buy", chat=USER)
    await c.press("Кнопка «100 Luna · 50 ⭐»", USER, "luna:pay:100", chat=USER)
    await c.press("Кнопка «История»", USER, "luna:history", chat=USER)

    c.section("Панель настроек — кнопки", "Панель открывается командой /setup в личке (см. выше).")
    for title, action in (
        ("Права команд", "perm"),
        ("Модерация · права", "perm:section:mod"),
        ("Префиксы", "prefix"),
        ("Защита сообщества", "spam"),
        ("Каналы и группы", "list"),
        ("Антифлуд", "flood"),
        ("Обзор", "stats"),
        ("Журнал", "log"),
        ("Доверенные", "trust"),
        ("Ранги", "ranks"),
        ("Подписка: выключить", "tsub:0"),
        ("Подписка: включить", "tsub:1"),
    ):
        await c.press(f"Кнопка «{title}»", ADMIN, f"pa:{GROUP}:{action}", chat=ADMIN)
        await c.say("", ADMIN, "/cancel", chat=ADMIN, record=False)

    # --- группа
    c.section("Группа: справка и статус")
    await c.say("Справка в группе", USER, "/help")
    await c.say("Подключить защиту", ADMIN, "/setup")
    await c.say("Состояние защиты", ADMIN, "/status")

    c.section("Защита группы")
    await c.say("Пишет тот, кто не подписан на канал", NEWBIE, "привет всем")
    for i in range(7):
        await c.say("", FLOODER, f"флуд {i}", record=False)
    await c.say(
        "Флуд: 8-е сообщение за 10 секунд",
        FLOODER,
        "флуд 7",
        note="Перед этим Флудер отправил 7 сообщений подряд. Дальнейшие его сообщения удаляются, "
        "пока он не пройдёт проверку в личке; с 14-го — мут.",
    )
    await c.say("Флудер нажимает «Пройти проверку» — CAPTCHA в личке", FLOODER, f"/start cap_{GROUP}", chat=FLOODER)

    c.section("Подсказки по командам", "Знак «?» после любой команды — как ей пользоваться.")
    await c.say("Подсказка: мут", ADMIN, "мут?")
    await c.say("Подсказка у участника без прав", USER, "бан?")

    c.section("Мут и бан")
    await c.say("Мут без срока", ADMIN, "мут", reply_to=USER)
    await c.say("Мут на 30 часов (число без единицы — часы)", ADMIN, "мут 30", reply_to=USER)
    await c.say("Мут на 30 минут с причиной", ADMIN, "мут 30м флуд", reply_to=USER)
    await c.say("Мут с причиной на новой строке", ADMIN, "мут 1ч\nспам", reply_to=USER)
    await c.say("Снять мут", ADMIN, "размут", reply_to=USER)
    await c.say("Бан на 7 дней с причиной", ADMIN, "бан 7д реклама", reply_to=KOLYA)
    await c.say("Снять бан", ADMIN, "разбан", reply_to=KOLYA)
    await c.say("Бан навсегда", ADMIN, "бан", reply_to=KOLYA)
    await c.say("Исключить (можно вернуться)", ADMIN, "кик", reply_to=OLYA)
    await c.say("Удалить сообщение", MOD, "удалить", reply_to=USER)

    c.section("Ошибки команд", "Исчезают сами через 20 секунд.")
    await c.say("Команда без адресата", ADMIN, "/mute")
    await c.say("Не хватает ранга", MOD, "бан", reply_to=USER)
    await c.say("Модератор — мут дольше суток", MOD, "мут 2д", reply_to=USER)
    await c.say("Нельзя наказать администратора", ADMIN, "мут", reply_to=ADMIN2)

    c.section("Предупреждения")
    await c.say("Предупреждение", MOD, "варн спам", reply_to=USER)
    await c.say("Второе", MOD, "варн", reply_to=USER)
    await c.say("Предупреждение на 7 дней с причиной", MOD, "пред на 7 дней\nмат", reply_to=OLYA)
    await c.say("Свои предупреждения", USER, "варны")
    await c.say("Снять последнее", MOD, "снять варн", reply_to=USER)
    await c.say("", MOD, "варн", reply_to=USER, record=False)
    await c.say("Лимит предупреждений (3 из 3)", MOD, "варн флуд", reply_to=USER)

    c.section("Ранги")
    await c.say("Сделать модератором", ADMIN, "повысить 1", reply_to=OLYA)
    await c.say("На ранг выше", ADMIN, "повысить", reply_to=OLYA)
    await c.say("На ранг ниже", ADMIN, "понизить", reply_to=OLYA)
    await c.say("Старший админ словами", ADMIN, "назначить ст админ", reply_to=OLYA)
    await c.say("Снять ранг совсем", ADMIN, "снять ранг", reply_to=OLYA)
    await c.say("Кто в модерации", USER, "ранги")
    await c.say("Список админов (без уведомлений)", USER, "админы")
    await c.say("Свой ранг", MOD, "кто я")
    await c.say("Участник пытается назначить", USER, "повысить 1", reply_to=OLYA)

    c.section("Списки и амнистия")
    await c.say("", ADMIN, "мут 2ч флуд", reply_to=USER, record=False)
    await c.say("", MOD, "варн оффтоп", reply_to=OLYA, record=False)
    await c.say("Банлист", ADMIN, "банлист")
    await c.say("Мутлист", MOD, "мутлист")
    await c.say("Предлист", MOD, "предлист")
    await c.say("Банлист у модератора", MOD, "банлист")
    await c.say("Амнистия", ADMIN, "амнистия")
    await c.press(
        "Подтверждение амнистии",
        ADMIN,
        session.of(SendMessage)[-1].reply_markup.inline_keyboard[0][0].callback_data,
        chat=GROUP,
    )

    c.section("Вернуть участника")
    st[(GROUP, KOLYA)] = "kicked"
    await c.say("Вернуть забаненного (не открывал личку с ботом)", ADMIN, "доб", reply_to=KOLYA)
    st[(GROUP, KOLYA)] = "left"
    await repo.mark_started(KOLYA)
    await c.say("Вернуть того, кто открывал личку с ботом", MOD, "вернуть", reply_to=KOLYA)
    st[(GROUP, USER)] = "member"
    await c.say("Человек уже в группе", MOD, "добавить", reply_to=USER)

    c.section("Жалобы")
    await c.say("Пожаловаться", USER, "репорт спам", reply_to=NEWBIE)
    await c.press("Модератор в личке нажимает «Мут 1 час»", ADMIN, f"rp:{GROUP}:{NEWBIE}:{c.mid - 1}:m", chat=ADMIN)

    c.section("Пинг и резервная копия")
    await c.say("Пинг в группе", USER, "пинг")
    await c.say("Пинг в личке", USER, "бот жив?", chat=USER)
    sqlite3.connect(app.db_path).close()
    await c.say("Резервная копия (только владелец)", OWNER, "бэкап", chat=OWNER)

    c.section("Свои права (доступ)", "Кто с какого ранга может пользоваться функцией.")
    await c.say("Таблица прав", ADMIN, "доступ")
    await c.say("Бан — только владелец", ADMIN, "доступ бан 5")
    await c.say("Модератор пробует поменять", MOD, "доступ мут 2")
    await c.say("Вернуть как было", ADMIN, "доступ сброс")

    c.section("Позвать всех (/all)", "Бот упоминает тех, кто писал в группе при нём.")
    await c.say("Админ зовёт всех", ADMIN, "алл собрание в 20:00")
    await c.say("Сразу ещё раз", ADMIN, "/all")

    c.section("Админ-меню владельца бота")
    await c.say("Владелец бота открывает админ-меню", OWNER, "/admin", chat=OWNER)

    c.section("Ссылка на группу", "Может любой подписанный участник; ответом — ссылка уходит человеку в личку.")
    await c.say("Участник просит ссылку", USER, "ссылка")
    await c.say("Ответом человеку, который запускал бота", ADMIN, "ссылка", reply_to=MOD)
    await c.say("Ответом человеку, который бота не запускал", ADMIN, "чат ссылка", reply_to=OLYA)

    c.section("Антиреклама от ботов", "Удаление без наказаний. Отметки уходят в отдельный журнал.")
    await repo.update_group(GROUP, log_chat_id=LOG_CHAT)
    await repo.update_group(GROUP, ads_enabled=True, ads_observe=False)
    await c.bot_post(
        "Бот сам прислал ссылку на чужой канал", "Новинки тут", button=("Открыть", "https://t.me/other_channel")
    )
    await c.bot_post("Бонус за депозит", "Лучшее казино! Забирай 200% к первому депозиту https://shop.example")
    await c.press("Последняя проверка", ADMIN, f"pa:{GROUP}:ads", chat=ADMIN)
    await c.bot_post(
        "Игровой бот с кнопкой на себя — остаётся", "Ход Васи", button=("Играть", "https://t.me/game_bot?start=1")
    )
    await repo.update_group(GROUP, log_chat_id=None)

    c.section(
        "Антимат и анти-18+", "Включаются в панели. Сообщение удаляется, короткое уведомление и запись в журнале."
    )
    await repo.update_group(GROUP, mat_enabled=True, nsfw_enabled=True, log_chat_id=LOG_CHAT)
    app.flood.reset(GROUP, USER)  # Вася флудил в разделе про антифлуд
    await repo.set_flood_state(GROUP, USER, "normal")
    await c.say("Участник матерится", USER, "да ну нахуй")
    await c.say("Мат с маскировкой (уведомление уже было — молча)", USER, "х у й")
    await c.say("Ссылка на 18+ сайт", OLYA, "го на pornhub")
    await c.say("Обычные слова не трогаются", OLYA, "застрахуй машину, а то небо хмурое")
    await repo.update_group(GROUP, mat_enabled=False, nsfw_enabled=False, log_chat_id=None)

    c.section(
        "Владелец бота сам себе",
        "В группах владелец бота — обычный участник, но может снять с себя наказания и поменять себе ранг.",
    )
    await c.say("Админ мутит владельца бота", ADMIN, "мут 1ч флуд", reply_to=OWNER)
    await c.say("Админ даёт ему предупреждение", ADMIN, "пред", reply_to=OWNER)
    await c.say("Владелец бота открывает «я»", OWNER, "/me", chat=OWNER)
    await c.press("Кнопка «Снять мут»", OWNER, f"me:{GROUP}:um", chat=OWNER)
    await c.say("В группе — ответом на своё сообщение", OWNER, "снять пред", reply_to=OWNER)
    await c.press("Кнопка «Заместитель»", OWNER, f"me:{GROUP}:r4", chat=OWNER)
    await c.say("Владелец группы понижает обратно", ADMIN, "снять ранг", reply_to=OWNER)

    c.section("Подключение и удаление группы", "Подключает и удаляет группу только её владелец.")
    group2 = GROUP2
    st.update({(group2, ADMIN): "creator", (group2, ADMIN2): "administrator", (group2, BOT_ID): "administrator"})
    await c.bot_added("Бота добавил не владелец", group2, ADMIN2)
    await c.press("Кнопку «Подключить защиту» нажимает не владелец", ADMIN2, f"gs:{group2}", chat=group2)
    await c.press("Кнопку нажимает владелец", ADMIN, f"gs:{group2}", chat=group2)
    await c.press("Панель → «Удалить группу»", ADMIN, f"pa:{GROUP}:drop", chat=ADMIN)
    await c.press(
        "Подтверждение «Удалить»",
        ADMIN,
        session.of(EditMessageText)[-1].reply_markup.inline_keyboard[0][0].callback_data,
        chat=ADMIN,
    )

    await app.tidy.close()
    await engine.dispose()
    workdir.cleanup()
    rendered = "\n".join(c.out)
    # Значения текущего процесса меняются при каждом запуске CI.
    rendered = re.sub(r"Регистрация — \d{2}\.\d{2}\.\d{4}", "Регистрация — ДД.ММ.ГГГГ", rendered)
    rendered = re.sub(r"память \d+ МБ", "память N МБ", rendered)
    rendered = re.sub(r"база \d+\.\d+ МБ", "база N МБ", rendered)
    rendered = re.sub(r"Понг! \d+ мс", "Понг! N мс", rendered)
    return re.sub(r"bot-[0-9_-]+\.db\.gz\n> \d+ КБ", "bot-YYYY-MM-DD_HH-MM.db.gz\n> N КБ", rendered)


if __name__ == "__main__":
    print(asyncio.run(run()))
