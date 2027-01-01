"""Сквозные тесты: настоящий Dispatcher aiogram, подменён только HTTP-уровень Bot API."""

from __future__ import annotations

import datetime as dt

import pytest
from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.exceptions import TelegramBadRequest, TelegramMigrateToChat
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.methods import (
    AnswerCallbackQuery,
    AnswerInlineQuery,
    AnswerPreCheckoutQuery,
    BanChatMember,
    CreateChatInviteLink,
    CreateInvoiceLink,
    DeleteMessage,
    EditMessageReplyMarkup,
    EditMessageText,
    GetChat,
    GetChatAdministrators,
    GetChatMember,
    GetChatMemberCount,
    GetMe,
    LeaveChat,
    RestrictChatMember,
    SendAnimation,
    SendAudio,
    SendDocument,
    SendInvoice,
    SendMessage,
    SendPhoto,
    SendRichMessage,
    SendSticker,
    SendVideo,
    SendVideoNote,
    SendVoice,
    UnbanChatMember,
)
from aiogram.types import (
    AcceptedGiftTypes,
    CallbackQuery,
    Chat,
    ChatFullInfo,
    ChatInviteLink,
    ChatMemberAdministrator,
    ChatMemberBanned,
    ChatMemberLeft,
    ChatMemberMember,
    ChatMemberOwner,
    Message,
    Update,
    User,
)

from bot.__main__ import build_dispatcher
from bot.context import build_context
from bot.database import create_engine, make_sessionmaker
from bot.repository import Repository
from bot.rich import to_legacy
from bot.services.stars import StarPayments
from bot.telegram_gateway import AiogramGateway

GROUP, CHANNEL, BOT_ID, ADMIN, USER = -100111, -100900, 999, 1, 42

# Роутеры — модульные объекты и подключаются к диспетчеру один раз.
DP = build_dispatcher()


def _admin(user: User) -> ChatMemberAdministrator:
    flags = {
        "can_be_edited": False,
        "is_anonymous": False,
        "can_manage_chat": True,
        "can_delete_messages": True,
        "can_manage_video_chats": False,
        "can_restrict_members": True,
        "can_promote_members": False,
        "can_change_info": False,
        "can_invite_users": True,
        "can_post_stories": False,
        "can_edit_stories": False,
        "can_delete_stories": False,
    }
    try:
        return ChatMemberAdministrator(user=user, **flags)
    except ValueError:  # новые обязательные поля в свежих версиях Bot API
        return ChatMemberAdministrator(user=user, can_send_welcome_messages=False, **flags)


class FakeSession(BaseSession):
    def __init__(self) -> None:
        super().__init__()
        self.calls: list = []
        self.statuses: dict[tuple[int, int], str] = {}
        self.reject_rich = False
        self.chats: dict[int, tuple[str, str, str | None]] = {}
        self.migrated: dict[int, int] = {}
        self.member_counts: dict[int, int] = {}
        self._mid = 500

    async def make_request(self, bot, method, timeout=None):
        self.calls.append(method)
        if isinstance(method, CreateInvoiceLink):
            return "https://t.me/$test_invoice"
        if isinstance(method, GetChatMember):
            user = User(id=method.user_id, is_bot=method.user_id == BOT_ID, first_name="u")
            status = self.statuses.get((method.chat_id, method.user_id), "left")
            if status == "creator":
                return ChatMemberOwner(user=user, is_anonymous=False)
            if status == "member":
                return ChatMemberMember(user=user)
            if status == "administrator":
                return _admin(user)
            if status == "kicked":
                return ChatMemberBanned(user=user, until_date=0)
            return ChatMemberLeft(user=user)
        if isinstance(method, GetChatAdministrators):
            out = []
            for (chat, uid), status in self.statuses.items():
                if chat != method.chat_id or status not in ("creator", "administrator"):
                    continue
                user = User(id=uid, is_bot=uid == BOT_ID, first_name=f"u{uid}")
                out.append(ChatMemberOwner(user=user, is_anonymous=False) if status == "creator" else _admin(user))
            return out
        if isinstance(method, SendRichMessage) and self.reject_rich:
            raise TelegramBadRequest(method=method, message="Bad Request: can't parse rich message")
        if isinstance(method, CreateChatInviteLink):
            return ChatInviteLink(
                invite_link=f"https://t.me/+inv{len(self.calls)}",
                creator=User(id=BOT_ID, is_bot=True, first_name="Bot"),
                creates_join_request=False,
                is_primary=False,
                is_revoked=False,
                name=method.name,
                member_limit=method.member_limit,
            )
        if isinstance(method, GetMe):
            return User(id=BOT_ID, is_bot=True, first_name="Bot", username="testbot")
        if isinstance(method, GetChatMemberCount):
            return self.member_counts.get(method.chat_id, 0)
        if isinstance(
            method,
            (
                SendRichMessage,
                SendMessage,
                SendDocument,
                SendInvoice,
                SendPhoto,
                SendVideo,
                SendAnimation,
                SendVoice,
                SendAudio,
                SendSticker,
                SendVideoNote,
            ),
        ):
            self._mid += 1
            ctype = "private" if method.chat_id > 0 else "supergroup"
            return Message(message_id=self._mid, date=dt.datetime.now(), chat=Chat(id=method.chat_id, type=ctype))
        if isinstance(
            method,
            (
                DeleteMessage,
                RestrictChatMember,
                AnswerCallbackQuery,
                AnswerPreCheckoutQuery,
                EditMessageReplyMarkup,
                EditMessageText,
                BanChatMember,
                UnbanChatMember,
                AnswerInlineQuery,
                LeaveChat,
            ),
        ):
            return True
        if isinstance(method, GetChat):
            if method.chat_id in self.migrated:
                raise TelegramMigrateToChat(
                    method=method,
                    message="Bad Request: group chat was upgraded",
                    migrate_to_chat_id=self.migrated[method.chat_id],
                )
            if method.chat_id not in self.chats:
                raise TelegramBadRequest(method=method, message="Bad Request: chat not found")
            ctype, title, username = self.chats[method.chat_id]
            return ChatFullInfo(
                id=method.chat_id,
                type=ctype,
                title=title,
                username=username,
                accent_color_id=0,
                max_reaction_count=0,
                accepted_gift_types=AcceptedGiftTypes(
                    unlimited_gifts=False,
                    limited_gifts=False,
                    unique_gifts=False,
                    premium_subscription=False,
                    gifts_from_channels=False,
                ),
            )
        raise AssertionError(f"Неожиданный запрос {type(method).__name__}")

    async def close(self):
        pass

    async def stream_content(self, *a, **kw):  # pragma: no cover
        raise NotImplementedError

    def of(self, cls):
        return [c for c in self.calls if isinstance(c, cls)]


@pytest.fixture
async def world(tmp_path):
    session = FakeSession()
    bot = Bot("123456:TEST", session=session)
    engine = await create_engine(f"sqlite+aiosqlite:///{tmp_path / 'e2e.db'}")
    repo = Repository(make_sessionmaker(engine))
    app = build_context(repo, AiogramGateway(bot, BOT_ID, "testbot"), dev_id=7000000001)
    app.stars = StarPayments(repo, bot)
    dp = DP
    DP.fsm.storage = MemoryStorage()  # состояние ввода не переходит между тестами
    session.statuses.update(
        {
            (GROUP, BOT_ID): "creator",
            (GROUP, ADMIN): "creator",
            (CHANNEL, BOT_ID): "creator",
            (CHANNEL, ADMIN): "member",
        }
    )  # владелец группы подписан на свой канал
    await repo.register_group(GROUP, "Группа")
    await repo.add_resource(GROUP, CHANNEL, "channel", "Канал", "https://t.me/chan", ADMIN)
    counter = {"u": 0, "m": 0}

    async def feed(update_kwargs: dict):
        counter["u"] += 1
        await dp.feed_update(bot, Update(update_id=counter["u"], **update_kwargs), app=app)

    def message(chat_id: int, user_id: int, text: str) -> dict:
        counter["m"] += 1
        ctype = "private" if chat_id > 0 else "supergroup"
        return {
            "message": Message(
                message_id=counter["m"],
                date=dt.datetime.now(),
                chat=Chat(id=chat_id, type=ctype, title="Группа" if chat_id < 0 else None),
                from_user=User(id=user_id, is_bot=False, first_name="Иван"),
                text=text,
            )
        }

    yield session, app, feed, message
    await app.tidy.close()
    await engine.dispose()


async def test_group_message_from_unsubscribed_user(world):
    session, _app, feed, message = world
    await feed(message(GROUP, USER, "привет"))
    assert len(session.of(DeleteMessage)) == 1
    # Короткое уведомление в группе — обычное HTML-сообщение, не rich.
    assert session.of(SendRichMessage) == []
    plain = session.of(SendMessage)
    assert len(plain) == 1 and plain[0].chat_id == GROUP and plain[0].parse_mode == "HTML"
    assert "подпишитесь" in plain[0].text
    assert plain[0].reply_markup.inline_keyboard[0][0].url == "https://t.me/chan"


async def test_group_message_from_subscribed_user(world):
    session, _app, feed, message = world
    session.statuses[(CHANNEL, USER)] = "member"
    await feed(message(GROUP, USER, "привет"))
    assert session.of(DeleteMessage) == [] and session.of(SendRichMessage) == []


async def test_start_sends_rich_welcome(world):
    session, app, feed, message = world
    await feed(message(USER, USER, f"/start sub_{GROUP}"))
    rich = session.of(SendRichMessage)
    assert rich and rich[0].chat_id == USER
    assert "<h3>" in rich[0].rich_message.html
    assert await app.repo.has_started(USER)


async def test_rich_fallback_to_plain_html(world):
    session, _app, feed, message = world
    session.reject_rich = True
    await feed(message(USER, USER, "/help"))
    plain = session.of(SendMessage)
    assert plain and plain[0].parse_mode == "HTML"
    assert "<h3>" not in plain[0].text and "<b>" in plain[0].text


async def test_flood_captcha_and_solve_via_button(world):
    session, app, feed, message = world
    session.statuses[(CHANNEL, USER)] = "member"
    await feed(message(USER, USER, "/start"))
    for _ in range(8):
        await feed(message(GROUP, USER, "спам"))
    assert await app.repo.get_flood_state(GROUP, USER) == "suspicious"
    captcha = await app.repo.pending_captcha(GROUP, USER)
    dm = [c for c in session.of(SendRichMessage) if c.chat_id == USER and "= ?" in c.rich_message.html]
    assert len(dm) == 1

    cb = CallbackQuery(
        id="cb1",
        from_user=User(id=USER, is_bot=False, first_name="Иван"),
        chat_instance="x",
        data=f"cap:{captcha.id}:{captcha.answer_idx}",
        message=Message(message_id=dm and 777, date=dt.datetime.now(), chat=Chat(id=USER, type="private")),
    )
    await feed({"callback_query": cb})
    assert await app.repo.get_flood_state(GROUP, USER) == "normal"
    edits = session.of(EditMessageText)
    assert edits and "пройдена" in edits[-1].rich_message.html


async def test_admin_setup_and_foreign_panel_button(world):
    session, app, feed, message = world
    await feed(message(GROUP, ADMIN, "/setup"))
    assert any("подключена" in c.text for c in session.of(SendMessage) if c.chat_id == GROUP)

    # Не-админ нажимает кнопку панели — отказ, настройки не меняются.
    cb = CallbackQuery(
        id="cb2",
        from_user=User(id=USER, is_bot=False, first_name="Иван"),
        chat_instance="x",
        data=f"pa:{GROUP}:tsub",
        message=Message(message_id=1, date=dt.datetime.now(), chat=Chat(id=USER, type="private")),
    )
    await feed({"callback_query": cb})
    answers = session.of(AnswerCallbackQuery)
    assert answers and answers[-1].show_alert
    assert (await app.repo.get_group(GROUP)).sub_enabled is True


async def test_non_admin_setup_is_treated_as_regular_message(world):
    session, _app, feed, message = world
    await feed(message(GROUP, USER, "/setup"))
    assert len(session.of(DeleteMessage)) == 1  # не подписан — удалено как обычное сообщение


def test_legacy_html_conversion():
    out, _ = to_legacy("<h3>Заголовок</h3><p>Текст</p><ul><li>a</li><li>b</li></ul><footer>f</footer>")
    assert out == "<b>Заголовок</b>\nТекст\n• a\n• b\n\n<i>f</i>"


async def test_asks_again_after_unsubscribing(world):
    """Подписался → написал → отписался: бот снова просит подписаться, а не удаляет молча."""
    from aiogram.types import ChatMemberLeft, ChatMemberMember, ChatMemberUpdated

    session, app, feed, message = world
    user = User(id=USER, is_bot=False, first_name="Иван")

    def channel_event(old, new) -> dict:
        return {
            "chat_member": ChatMemberUpdated(
                chat=Chat(id=CHANNEL, type="channel", title="Канал"),
                from_user=user,
                date=dt.datetime.now(),
                old_chat_member=old(user=user),
                new_chat_member=new(user=user),
            )
        }

    def asks() -> int:
        return len([m for m in session.of(SendMessage) if m.chat_id == GROUP and "подпиш" in m.text])

    await feed(message(GROUP, USER, "1"))
    assert asks() == 1
    session.statuses[(CHANNEL, USER)] = "member"
    await feed(channel_event(ChatMemberLeft, ChatMemberMember))
    await feed(message(GROUP, USER, "2"))
    assert len(session.of(DeleteMessage)) == 1  # подписан — сообщение осталось
    session.statuses[(CHANNEL, USER)] = "left"
    await feed(channel_event(ChatMemberMember, ChatMemberLeft))
    app.guard._cooldowns.pop(("subg", GROUP))  # прошло больше 10 с — общая пауза группы истекла
    await feed(message(GROUP, USER, "3"))
    assert len(session.of(DeleteMessage)) == 2 and asks() == 2


async def test_plain_start_does_not_show_group_rules(world):
    session, app, feed, message = world
    await app.repo.mark_sub_block(GROUP, USER)
    await feed(message(USER, USER, "/start"))
    rich = session.of(SendRichMessage)
    assert rich and all("Правила «" not in (m.rich_message.html or "") for m in rich)
