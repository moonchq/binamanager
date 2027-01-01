"""Система массового призыва (/all): сервис, медиа, шаблоны, лимиты, панель, миграции."""

from __future__ import annotations

import datetime as dt
import sqlite3
from types import SimpleNamespace

from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter
from aiogram.methods import (
    AnswerCallbackQuery,
    EditMessageText,
    SendMessage,
    SendPhoto,
    SendRichMessage,
    SendSticker,
)
from aiogram.types import (
    CallbackQuery,
    Chat,
    Message,
    PhotoSize,
    Sticker,
    User,
)

from bot.database import create_engine, make_sessionmaker
from bot.handlers import mention_all
from bot.handlers.mention_all import _parse, _split_template
from bot.repository import Repository
from bot.services.mentions import (
    CAPTION_LIMIT,
    MAX_ENTITIES,
    TEXT_LIMIT,
    HeaderSpec,
    MediaRef,
    MemberCandidate,
    build_plan,
    dump_allowed_ids,
    media_from_command,
    media_from_message,
    parse_allowed_ids,
    parse_template_input,
    render_header,
    render_mention,
)
from bot.services.ranks import Rank

from . import test_e2e
from .test_e2e import ADMIN, GROUP, USER

world = test_e2e.world
GROUP2 = -100222
TGADMIN = 2


# =====================================================================
# Чистые функции: разбор, упоминания, шаблоны
# =====================================================================
def test_allowed_ids_parse_and_dump():
    assert parse_allowed_ids(None) == []
    assert parse_allowed_ids("не json") == []
    assert parse_allowed_ids('{"a": 1}') == []
    assert parse_allowed_ids('[1, "2", "x", -5, 1, 0]') == [1, 2]
    assert dump_allowed_ids([2, 1, 2]) == "[1, 2]"
    assert dump_allowed_ids([]) is None


def test_parse_aliases_and_template_split():
    assert _parse("/all@testbot привет", "testbot") == "привет"
    assert _parse("/all@other привет", "testbot") is None
    assert _parse("всем сюда", "testbot") == ""
    assert _split_template("шаблон срочно текст") == ("срочно", "текст")
    assert _split_template("tpl @Игра") == ("игра", "")
    assert _split_template("шаблон") == ("", "")
    assert _split_template("просто текст") == (None, "просто текст")


def test_render_mention_priority_and_no_fake_usernames():
    with_user = MemberCandidate(11, "Аня <3", "Anya_Ok")
    assert render_mention(with_user) == "@anya_ok"
    assert render_mention(with_user, "links") == '<a href="tg://user?id=11">Аня &lt;3</a>'
    weird = MemberCandidate(12, "Имя с эмодзи 🚀 и «кавычками»", "not a username!")
    html = render_mention(weird)
    assert html.startswith('<a href="tg://user?id=12">') and "🚀" in html and "&lt;" not in html
    no_name = MemberCandidate(13, "", None)
    assert render_mention(no_name) == '<a href="tg://user?id=13">ID 13</a>'
    short = MemberCandidate(14, "X", "abc")  # слишком короткий для Telegram username
    assert "tg://user?id=14" in render_mention(short)


def test_render_header_styles_and_escaping():
    spec = HeaderSpec(
        actor_html='<a href="tg://user?id=1">Админ</a>',
        title="Срочный сбор <b>",
        body="Все <сюда>",
        emoji="🚨",
        style="banner",
        template_name="x",
    )
    out = render_header(spec)
    assert "🚨" in out and "Срочный сбор &lt;b&gt;" in out and "Все &lt;сюда&gt;" in out
    plain = render_header(HeaderSpec(actor_html="A", title="Т", body="B", style="plain", template_name="x"))
    assert plain.startswith("<b>Т</b>") and "🚨" not in plain
    compact = render_header(
        HeaderSpec(actor_html="A", title="Т", body="B", emoji="🔔", style="compact", template_name="x")
    )
    assert compact.startswith("🔔 <b>Т</b> — B")
    legacy = render_header(HeaderSpec(actor_html="A", extra="сбор"))
    assert "зовёт всех</b>: сбор" in legacy


def test_parse_template_input_formats_and_validation():
    data, err = parse_template_input(
        "Название: Срочно\nЗаголовок: Срочный сбор участников!\n"
        "Текст: Все в голосовой чат\nЭмодзи: 🚨\nРежим: links\nПоказ: separate\nСтиль: compact"
    )
    assert err is None
    assert data == {
        "name": "срочно",
        "title": "Срочный сбор участников!",
        "body": "Все в голосовой чат",
        "emoji": "🚨",
        "mention_mode": "links",
        "layout": "separate",
        "style": "compact",
    }
    data, err = parse_template_input("Игра | 🔔 Все сюда! | Собираемся | 🔔 | auto | inline | banner")
    assert err is None and data["name"] == "игра" and data["title"] == "🔔 Все сюда!"
    assert parse_template_input("")[1]
    assert parse_template_input("одна строка")[1]
    assert parse_template_input("название: | заголовок: X")[1]
    assert parse_template_input("название: a | заголовок: X | текст: Y | эмодзи: Z | режим: плохо")[1]
    assert parse_template_input("название: a | заголовок: X | текст: Y | эмодзи: Z | показ: плохо")[1]
    assert parse_template_input("название: a | заголовок: X | текст: Y | эмодзи: Z | стиль: плохо")[1]


# =====================================================================
# План отправки: лимиты, caption, стикер/кружок
# =====================================================================
def _links(n: int, name_len: int = 100) -> list[str]:
    return [f'<a href="tg://user?id={i}">{"И" * name_len}{i}</a>' for i in range(n)]


def test_build_plan_photo_caption_inline():
    header = "📢 <b>Сбор</b>"
    tokens = ["@one", "@two"]
    plan = build_plan(header, tokens, MediaRef("photo", "f1"), "inline", True)
    assert len(plan) == 1
    assert plan[0].media_kind == "photo" and plan[0].media_file_id == "f1"
    assert "@one, @two" in plan[0].text and header in plan[0].text
    assert plan[0].caption_fallback and plan[0].mentions == 2


def test_build_plan_sticker_and_video_note_have_no_caption():
    for kind in ("sticker", "video_note"):
        plan = build_plan("📢 <b>Сбор</b>", ["@one", "@two"], MediaRef(kind, "f"), "inline", True)
        assert len(plan) == 2
        assert plan[0].media_kind == kind and plan[0].text == "" and not plan[0].caption_fallback
        assert plan[1].media_kind is None and "@one, @two" in plan[1].text
        assert "Сбор" in plan[1].text


def test_build_plan_long_header_goes_separate_without_caption():
    header = "📢 <b>Сбор</b>\n" + ("x" * 1100)
    plan = build_plan(header, ["@one"], MediaRef("video", "v"), "inline", True)
    assert plan[0].media_kind == "video" and plan[0].text == ""
    assert any(p.media_kind is None and "@one" in p.text for p in plan[1:])


def test_build_plan_caption_overflow_keeps_mentions_in_text():
    header = "📢 <b>Сбор</b>"
    tokens = _links(50, 100)  # не влезает в один caption 1024
    plan = build_plan(header, tokens, MediaRef("document", "doc"), "inline", True)
    assert plan[0].media_kind == "document" and plan[0].mentions > 0
    assert len(plan[0].text) <= CAPTION_LIMIT
    assert sum(p.mentions for p in plan if p.media_kind is None) + plan[0].mentions == 50
    assert all(p.media_kind is None for p in plan[1:])
    assert all(len(p.text) <= TEXT_LIMIT for p in plan if p.media_kind is None)
    assert all(len(p.text) <= CAPTION_LIMIT for p in plan if p.media_kind)


def test_build_plan_large_group_splits_at_limits_without_cutting_names():
    tokens = _links(400, 80)  # ~26 000+ символов и 400 ссылок
    plan = build_plan("📢 <b>Все сюда</b>", tokens, None, "inline", True)
    assert len(plan) >= 4
    total = 0
    for pm in plan:
        assert len(pm.text) <= TEXT_LIMIT
        assert pm.mentions <= MAX_ENTITIES
        total += pm.mentions
        # ни одно имя не разрезано
        assert pm.text.count("<a href=") == pm.mentions
        assert pm.text.count("</a>") == pm.mentions
    assert total == 400
    assert "Все сюда" in plan[0].text
    for pm in plan:
        assert not pm.text.endswith("И")  # не обрубленное имя


def test_build_plan_separate_layout_and_disabled_media():
    header = "📢 <b>Сбор</b>"
    plan = build_plan(header, ["@one"], MediaRef("photo", "f"), "separate", True)
    assert plan[0].media_kind == "photo" and plan[0].text == header
    assert plan[1].media_kind is None and "@one" in plan[1].text
    no_media = build_plan(header, ["@one"], MediaRef("photo", "f"), "inline", False)
    assert len(no_media) == 1 and no_media[0].media_kind is None
    assert "Сбор" in no_media[0].text and "@one" in no_media[0].text


def test_media_from_message_and_reply():
    photo_small = PhotoSize(file_id="small", file_unique_id="s", width=10, height=10)
    photo_big = PhotoSize(file_id="big", file_unique_id="b", width=100, height=100)
    msg = SimpleNamespace(content_type="photo", photo=[photo_small, photo_big])
    assert media_from_message(msg) == MediaRef("photo", "big")
    assert media_from_message(SimpleNamespace(content_type="text")) is None
    sticker_msg = SimpleNamespace(content_type="sticker", sticker=SimpleNamespace(file_id="st"))
    reply_cmd = SimpleNamespace(content_type="text", text="/all", reply_to_message=sticker_msg)
    assert media_from_command(reply_cmd) == MediaRef("sticker", "st")
    own = SimpleNamespace(content_type="video", video=SimpleNamespace(file_id="vid"), reply_to_message=sticker_msg)
    assert media_from_command(own) == MediaRef("video", "vid")


# =====================================================================
# Сервис: фильтры, отправка, FloodWait, интервалы, массовые ошибки
# =====================================================================
class MiniGateway:
    """Минимальный шлюз для тестов сервиса."""

    def __init__(self) -> None:
        self.sent: list[tuple[int, str]] = []
        self.media: list[tuple[int, str, str, str | None]] = []
        self.member_count: int | None = None
        self.fail_text = False
        self.fail_media = False
        self.retry_after: list[int] = []
        self.admins: list = []
        self.text_attempts: list[tuple[int, str]] = []

    async def list_admins(self, chat_id: int):
        return self.admins

    async def get_member_count(self, chat_id: int):
        return self.member_count

    async def send_message(self, chat_id: int, text: str, keyboard=None):
        self.text_attempts.append((chat_id, text))
        if self.retry_after:
            wait = self.retry_after.pop(0)
            raise TelegramRetryAfter(
                method=SendMessage(chat_id=chat_id, text=text), message="Too Many Requests", retry_after=wait
            )
        if self.fail_text:
            raise TelegramBadRequest(method=SendMessage(chat_id=chat_id, text=text), message="Bad Request: can't parse")
        self.sent.append((chat_id, text))
        return len(self.sent)

    async def send_media(self, chat_id: int, kind: str, file_id: str, caption: str | None = None):
        if self.fail_media:
            return None
        self.media.append((chat_id, kind, file_id, caption))
        return len(self.media) + 1000


async def test_service_filters_and_coverage(env):
    repo, app, gw = env.app.repo, env.app, env.gw
    await repo.note_member(GROUP, 201, "Аня", username="Anya")
    await repo.note_member(GROUP, 202, "Бот", is_bot=True)
    await repo.note_member(GROUP, 203, "Исключённый")
    await repo.note_member(GROUP, 204, "Отказавшийся")
    await repo.note_member(GROUP, 205, "Забаненный")
    await repo.note_member(GROUP, 206, "Модератор")
    await repo.note_member(GROUP, 207, "Участник без username")
    await repo.set_rank(GROUP, 206, Rank.MODERATOR, ADMIN, "Модератор")
    await repo.add_mention_exclusion(GROUP, 203, "Исключённый", ADMIN)
    await repo.add_ban(GROUP, 205, "Забаненный", 0, "", ADMIN)
    await repo.set_mention_optout(GROUP, 204, True)
    gw.member_counts[GROUP] = 500

    group = await repo.get_group(GROUP)
    members, known, total = await app.mentions.collect(gw, group, ADMIN)
    ids = [m.user_id for m in members]
    # Боты, администраторы, забаненные и отказавшиеся не призываются всегда;
    # ручной чёрный список из старой версии больше не исключает.
    assert 201 in ids and 207 in ids and 203 in ids and 206 in ids
    assert 204 not in ids and 205 not in ids and 202 not in ids and ADMIN not in ids
    assert known == 7  # только note_member-записи
    assert total == 500  # честный охват: знаем/всего

    # Старые скрытые флаги исключений больше не влияют на выборку.
    await repo.update_group(
        GROUP,
        mention_exclude_blacklist=False,
        mention_respect_optout=False,
        mention_exclude_bots=False,
        mention_exclude_admins=False,
    )
    group = await repo.get_group(GROUP)
    members2, _, _ = await app.mentions.collect(gw, group, ADMIN)
    ids2 = {m.user_id for m in members2}
    assert {201, 203, 206, 207} <= ids2
    assert {202, 204, 205, ADMIN}.isdisjoint(ids2)

    # Ограничение количества участников.
    await repo.update_group(GROUP, mention_max_people=2)
    group = await repo.get_group(GROUP)
    limited, _, _ = await app.mentions.collect(gw, group, ADMIN)
    assert len(limited) == 2


async def test_service_active_window_and_all_category(env):
    repo, app = env.app.repo, env.app
    await repo.note_member(GROUP, 301, "Старый")
    env.clock.advance(31 * 86400)
    await repo.note_member(GROUP, 302, "Новый", username="new_man")
    group = await repo.get_group(GROUP)  # active / 30 дней
    members, _, _ = await app.mentions.collect(env.gw, group, ADMIN)
    assert [m.user_id for m in members] == [302]
    await repo.update_group(GROUP, mention_category="all")
    group = await repo.get_group(GROUP)
    members, _, _ = await app.mentions.collect(env.gw, group, ADMIN)
    assert {m.user_id for m in members} == {301, 302}
    # порядок: недавние первыми
    assert members[0].user_id == 302


async def test_service_summon_media_caption_and_log(env):
    repo, app, gw = env.app.repo, env.app, env.gw
    await repo.note_member(GROUP, 401, "Аня", username="anya")
    await repo.note_member(GROUP, 402, "Без username")
    await repo.update_group(GROUP, mention_interval=0, mention_cooldown=0)
    group = await repo.get_group(GROUP)
    gw.member_counts[GROUP] = 2
    res = await app.mentions.summon(gw, group, ADMIN, "Админ", media=MediaRef("photo", "photo-file"))
    assert res.found == 2 and res.sent == 2 and res.messages == 1 and res.errors == 0
    assert res.coverage_known == 2 and res.coverage_total == 2
    assert len(gw.sent_media) == 1
    chat_id, kind, file_id, caption = gw.sent_media[0]
    assert chat_id == GROUP and kind == "photo" and file_id == "photo-file"
    assert "@anya" in caption and "tg://user?id=402" in caption and "tg://user?id=401" not in caption
    assert not gw.sent  # всё ушло подписью


async def test_service_caption_fallback_and_retry_after(env):
    repo, app = env.app.repo, env.app
    await repo.note_member(GROUP, 501, "Один")
    await repo.update_group(GROUP, mention_interval=0)
    group = await repo.get_group(GROUP)
    gw = MiniGateway()
    gw.fail_media = True
    sleeps: list[float] = []
    app.mentions._sleep = lambda seconds: _record_sleep(sleeps, seconds)
    res = await app.mentions.summon(gw, group, ADMIN, "Админ", media=MediaRef("photo", "p"))
    assert res.sent == 1 and res.messages == 1 and res.errors == 1
    assert gw.media == [] and len(gw.sent) == 1  # подпись ушла текстом

    # FloodWait: повтор после паузы; слишком длинный — фиксируем ошибку без бесконечного ожидания.
    gw = MiniGateway()
    gw.retry_after = [2, 2]
    sleeps.clear()
    app.mentions._sleep = lambda seconds: _record_sleep(sleeps, seconds)
    res = await app.mentions.summon(gw, group, ADMIN, "Админ")
    assert res.sent == 1 and res.errors == 0 and sleeps == [2.0, 2.0]

    gw = MiniGateway()
    gw.retry_after = [999]
    sleeps.clear()
    res = await app.mentions.summon(gw, group, ADMIN, "Админ")
    assert res.sent == 0 and res.errors == 1 and sleeps == []  # retry_after > MAX_WAIT не ждём


async def test_service_intervals_and_abort_on_mass_errors(env):
    repo, app = env.app.repo, env.app
    for uid in range(600, 800):
        await repo.note_member(GROUP, uid, f"Человек {uid} " + "д" * 60)
    await repo.update_group(GROUP, mention_interval=2)
    group = await repo.get_group(GROUP)
    gw = MiniGateway()
    sleeps: list[float] = []
    app.mentions._sleep = lambda seconds: _record_sleep(sleeps, seconds)
    res = await app.mentions.summon(gw, group, ADMIN, "Админ")
    assert res.planned >= 4 and res.messages == res.planned and res.sent == 200
    assert sleeps == [1] * (res.planned - 1)  # фиксированный интервал 1 с, без паузы после последнего

    # Массовые ошибки: после 3 подряд сообщений призыв останавливается, остаток — в ошибки.
    gw = MiniGateway()
    gw.fail_text = True
    slept: list[float] = []
    app.mentions._sleep = lambda seconds: _record_sleep(slept, seconds)
    res = await app.mentions.summon(gw, group, ADMIN, "Админ")
    assert res.sent == 0 and res.messages == 0
    assert len(gw.text_attempts) == 3  # было 3 попытки, а не весь план
    assert res.errors == res.planned  # 3 неудачных + остаток не отправлялся
    assert len(slept) == 3  # пауза после каждой из трёх неудачных попыток


async def _record_sleep(sleeps: list[float], seconds: float) -> None:
    sleeps.append(seconds)


async def test_service_template_overrides_media_from_template(env):
    repo, app = env.app.repo, env.app
    await repo.note_member(GROUP, 701, "Игрок", username="gamer")
    await repo.update_group(GROUP, mention_interval=0)
    group = await repo.get_group(GROUP)
    tpl = await repo.save_mention_template(
        GROUP,
        "игра",
        "Начинаем игру!",
        "Все в голосовой чат",
        emoji="🎮",
        mention_mode="links",
        layout="separate",
        media_kind="sticker",
        media_file_id="st",
    )
    gw = MiniGateway()
    res = await app.mentions.summon(gw, group, ADMIN, "Админ", template=tpl)
    assert res.sent == 1 and res.messages == 3  # стикер + заголовок + упоминания
    # стикер уходит без подписи, затем отдельный заголовок и отдельные упоминания
    assert gw.media[0][1] == "sticker" and gw.media[0][3] is None
    assert len(gw.sent) == 2 and "Начинаем игру!" in gw.sent[0][1]
    assert "tg://user?id=701" in gw.sent[1][1]
    assert "@gamer" not in " ".join(t for _, t in gw.sent)  # режим links — всегда ссылка


# =====================================================================
# Репозиторий: независимость групп, перенос и удаление
# =====================================================================
async def test_repository_templates_optout_exclusions_logs_isolated(env):
    repo = env.app.repo
    await repo.register_group(GROUP2, "Вторая")
    t1 = await repo.save_mention_template(GROUP, "Сбор", "Т1", "Тело")
    await repo.save_mention_template(GROUP2, "Сбор", "Т2", "Тело 2")
    t1b = await repo.save_mention_template(GROUP, "Сбор", "Т1 обновлён", "Новое тело")
    assert t1b.id == t1.id and t1b.title == "Т1 обновлён"
    assert (await repo.get_mention_template(GROUP, "@сбор")).title == "Т1 обновлён"
    assert (await repo.get_mention_template(GROUP, "сбор")).group_id == GROUP
    assert (await repo.get_mention_template(GROUP2, "сбор")).title == "Т2"
    assert [t.title for t in await repo.list_mention_templates(GROUP)] == ["Т1 обновлён"]
    assert [t.title for t in await repo.list_mention_templates(GROUP2)] == ["Т2"]
    assert await repo.delete_mention_template(GROUP, t1.id) is True
    assert await repo.get_mention_template(GROUP2, "сбор") is not None
    assert await repo.delete_mention_template(GROUP, t1.id) is False

    assert await repo.add_mention_exclusion(GROUP, 900, "Плохой", ADMIN) is True
    assert await repo.add_mention_exclusion(GROUP, 900, "Плохой", ADMIN) is False
    assert await repo.add_mention_exclusion(GROUP2, 900, "Плохой", ADMIN) is True
    assert {e.user_id for e in await repo.list_mention_exclusions(GROUP)} == {900}
    assert await repo.remove_mention_exclusion(GROUP, 900) is True
    assert await repo.mention_exclusion_ids(GROUP) == set()
    assert await repo.mention_exclusion_ids(GROUP2) == {900}

    assert await repo.set_mention_optout(GROUP, 901, True) is True
    assert await repo.set_mention_optout(GROUP, 901, True) is False
    assert await repo.is_mention_opted_out(GROUP, 901) is True
    assert await repo.is_mention_opted_out(GROUP2, 901) is False
    assert await repo.count_mention_optouts(GROUP) == 1
    assert await repo.set_mention_optout(GROUP, 901, False) is True

    log_id = await repo.add_mention_log(
        GROUP,
        ADMIN,
        "Админ",
        10,
        9,
        2,
        1,
        template_name="сбор",
        media_kind="photo",
        text_preview="сбор",
        coverage_known=4,
        coverage_total=100,
    )
    logs = await repo.list_mention_logs(GROUP, 5)
    assert logs[0].id == log_id and logs[0].found_count == 10 and logs[0].coverage_total == 100
    assert await repo.list_mention_logs(GROUP2) == []

    # Перенос группы (обычная → супергруппа) захватывает и новые таблицы.
    await repo.save_mention_template(GROUP, "перенос", "Т", "Тело")
    await repo.add_mention_exclusion(GROUP, 902, "X", ADMIN)
    await repo.note_member(GROUP, 903, "Участник")
    new_id = -100999
    await repo.migrate_group(GROUP, new_id)
    assert await repo.get_mention_template(new_id, "перенос") is not None
    assert await repo.get_mention_template(GROUP, "перенос") is None
    assert await repo.is_mention_opted_out(new_id, 901) is False
    assert await repo.mention_exclusion_ids(new_id) == {902}
    assert await repo.count_group_members(new_id) >= 1
    assert len(await repo.list_mention_logs(new_id)) == 1
    await repo.delete_group(new_id)
    assert await repo.get_mention_template(new_id, "перенос") is None
    assert await repo.list_mention_logs(new_id) == []
    assert await repo.count_group_members(new_id) == 0


async def test_optout_expires_after_six_hours(env):
    repo, app, gw = env.app.repo, env.app, env.gw
    await repo.note_member(GROUP, 950, "Отказник")
    await repo.set_mention_optout(GROUP, 950, True)
    assert await repo.is_mention_opted_out(GROUP, 950) is True
    env.clock.advance(6 * 3600 + 1)
    assert await repo.is_mention_opted_out(GROUP, 950) is False
    members, _, _ = await app.mentions.collect(gw, await repo.get_group(GROUP), ADMIN)
    assert 950 in [m.user_id for m in members]


# =====================================================================
# Миграция старой БД
# =====================================================================
async def test_migration_adds_mention_columns_and_tables(tmp_path):
    path = tmp_path / "legacy.db"
    con = sqlite3.connect(path)
    con.executescript("""
        CREATE TABLE groups (
            chat_id BIGINT PRIMARY KEY, title VARCHAR(255), sub_enabled BOOLEAN,
            flood_enabled BOOLEAN, flood_window INTEGER, captcha_threshold INTEGER,
            mute_threshold INTEGER, mute_minutes INTEGER, ads_enabled BOOLEAN,
            mat_enabled BOOLEAN, nsfw_enabled BOOLEAN, voice_text_enabled BOOLEAN,
            warn_limit INTEGER, warn_mute_minutes INTEGER, log_chat_id BIGINT,
            invite_link VARCHAR(128), perms TEXT, owner_bot_id BIGINT,
            added_by BIGINT, added_by_name VARCHAR(128), created_at BIGINT
        );
        CREATE TABLE group_members (
            group_id BIGINT, user_id BIGINT, name VARCHAR(128), last_seen BIGINT,
            PRIMARY KEY (group_id, user_id)
        );
        INSERT INTO groups (chat_id, title, sub_enabled, flood_enabled, flood_window,
            captcha_threshold, mute_threshold, mute_minutes, ads_enabled, mat_enabled,
            nsfw_enabled, voice_text_enabled, warn_limit, warn_mute_minutes, created_at)
        VALUES (-100555, 'Старая группа', 1, 1, 10, 8, 14, 30, 1, 0, 0, 0, 3, 1440, 100);
        INSERT INTO group_members (group_id, user_id, name, last_seen)
        VALUES (-100555, 800, 'Старый участник', 123);
    """)
    con.commit()
    con.close()

    engine = await create_engine(f"sqlite+aiosqlite:///{path}")
    repo = Repository(make_sessionmaker(engine))
    try:
        group = await repo.get_group(-100555)
        assert group.title == "Старая группа"
        assert group.mention_enabled is True and group.mention_media_enabled is True
        assert group.mention_cooldown == 300 and group.mention_window_days == 30
        assert group.mention_category == "active"
        assert group.mention_exclude_admins is True and group.mention_exclude_bots is True
        assert group.mention_exclude_blacklist is True and group.mention_respect_optout is True
        assert group.mention_max_people == 0 and group.mention_interval == 1
        members = await repo.mention_members(-100555, None)
        assert members == [(800, "Старый участник", None, False, 123)]
        # новые таблицы созданы и работают
        tpl = await repo.save_mention_template(-100555, "test", "Заголовок", "Текст")
        assert tpl.id and await repo.get_mention_template(-100555, "test") is not None
    finally:
        await engine.dispose()


# =====================================================================
# Панель, ввод и медиа в e2e
# =====================================================================
def _cb(data: str, from_id: int = ADMIN, message_id: int = 1) -> CallbackQuery:
    return CallbackQuery(
        id=f"cb-{data}",
        from_user=User(id=from_id, is_bot=False, first_name=f"u{from_id}"),
        chat_instance="x",
        data=data,
        message=Message(
            message_id=message_id,
            date=dt.datetime.now(),
            chat=Chat(id=from_id, type="private"),
        ),
    )


def _edited_html(session) -> list[str]:
    out = []
    for call in session.of(EditMessageText):
        if getattr(call, "rich_message", None) is not None and getattr(call.rich_message, "html", None):
            out.append(call.rich_message.html)
        elif call.text:
            out.append(call.text)
    return out


async def _private(world, user_id: int, text: str, **extra) -> None:
    _session, _app, feed, message = world
    update = message(user_id, user_id, text)
    update["message"] = update["message"].model_copy(update=extra) if extra else update["message"]
    await feed(update)


def _photo_msg(user_id: int, caption: str | None, file_id: str = "photo-1", mid: int = 900) -> dict:
    return {
        "message": Message(
            message_id=mid,
            date=dt.datetime.now(),
            chat=Chat(id=GROUP, type="supergroup", title="Группа"),
            from_user=User(id=user_id, is_bot=False, first_name=f"user{user_id}"),
            caption=caption,
            photo=[PhotoSize(file_id=file_id, file_unique_id="u", width=100, height=100)],
        )
    }


async def test_e2e_media_caption_photo_and_reply_sticker(world):
    session, app, feed, _message = world
    mention_all._paused._data.clear()
    await app.repo.update_group(GROUP, mention_cooldown=0, mention_interval=0)
    await app.repo.note_member(GROUP, 500, "Аня", username="Anya")
    await app.repo.note_member(GROUP, 501, "Боб")

    await feed(_photo_msg(ADMIN, "/all смотрите фото"))
    photos = session.of(SendPhoto)
    assert len(photos) == 1 and photos[0].chat_id == GROUP
    assert photos[0].photo == "photo-1" and photos[0].parse_mode == "HTML"
    assert "@anya" in photos[0].caption and "tg://user?id=501" in photos[0].caption
    assert "смотрите фото" in photos[0].caption

    # Стикер ответом на /all: без подписи, упоминания отдельным сообщением.
    sticker = Message(
        message_id=1,
        date=dt.datetime.now(),
        chat=Chat(id=GROUP, type="supergroup"),
        from_user=User(id=500, is_bot=False, first_name="Аня"),
        sticker=Sticker(
            file_id="sticker-1",
            file_unique_id="s",
            type="regular",
            width=512,
            height=512,
            is_animated=False,
            is_video=False,
        ),
    )
    cmd = Message(
        message_id=950,
        date=dt.datetime.now(),
        chat=Chat(id=GROUP, type="supergroup", title="Группа"),
        from_user=User(id=ADMIN, is_bot=False, first_name="Админ"),
        text="/all",
        reply_to_message=sticker,
    )
    mention_all._paused._data.clear()
    await feed({"message": cmd})
    sent_stickers = session.of(SendSticker)
    assert sent_stickers and sent_stickers[-1].sticker == "sticker-1"
    assert getattr(sent_stickers[-1], "caption", None) is None
    texts_sent = [c.text for c in session.of(SendMessage) if c.chat_id == GROUP and c.text]
    assert any("tg://user?id=501" in t or "@anya" in t for t in texts_sent)

    # Кружок ответом на /all — тоже отдельно, без caption.
    from aiogram.methods import SendVideoNote
    from aiogram.types import VideoNote

    vn = Message(
        message_id=2,
        date=dt.datetime.now(),
        chat=Chat(id=GROUP, type="supergroup"),
        from_user=User(id=500, is_bot=False, first_name="Аня"),
        video_note=VideoNote(file_id="vn-1", file_unique_id="v", length=240, duration=3),
    )
    cmd2 = cmd.model_copy(update={"message_id": 951, "reply_to_message": vn})
    mention_all._paused._data.clear()
    await feed({"message": cmd2})
    vns = session.of(SendVideoNote)
    assert vns and vns[-1].video_note == "vn-1"
    assert getattr(vns[-1], "caption", None) is None
    assert any("tg://user?id=501" in (c.text or "") for c in session.of(SendMessage) if c.chat_id == GROUP)


async def test_e2e_optout_and_template_panel_flow(world):
    session, app, feed, message = world
    mention_all._paused._data.clear()
    await app.repo.note_member(GROUP, 500, "Аня", username="anya")
    await app.repo.note_member(GROUP, 501, "Боб")

    # Участник сам отказывается на 6 часов и возвращается; работают алиасы.
    await feed(message(GROUP, 500, "/all off"))
    assert await app.repo.is_mention_opted_out(GROUP, 500) is True
    await feed(message(GROUP, 500, "/all on"))
    assert await app.repo.is_mention_opted_out(GROUP, 500) is False
    await feed(message(GROUP, 500, "/off"))
    assert await app.repo.is_mention_opted_out(GROUP, 500) is True
    await feed(message(GROUP, 500, "анрег"))
    assert await app.repo.is_mention_opted_out(GROUP, 500) is True
    await feed(message(GROUP, 500, "/on"))
    assert await app.repo.is_mention_opted_out(GROUP, 500) is False
    await feed(message(GROUP, 500, "офф"))
    assert await app.repo.is_mention_opted_out(GROUP, 500) is True

    mark = len(session.calls)
    await feed(message(GROUP, ADMIN, "/all"))
    call_slice = session.calls[mark:]
    sent = "\n".join([c.text or "" for c in call_slice if isinstance(c, SendMessage) and c.chat_id == GROUP])
    sent += "\n".join(
        [c.rich_message.html for c in call_slice if isinstance(c, SendRichMessage) and c.chat_id == GROUP]
    )
    assert "tg://user?id=501" in sent and "tg://user?id=500" not in sent

    # Панель: открытие раздела «Система призывов», лишних кнопок нет.
    session.member_counts[GROUP] = 50
    await feed({"callback_query": _cb(f"pa:{GROUP}:all")})
    host = session.of(EditMessageText)[-1]
    html = _edited_html(session)[-1]
    assert "Система призывов" in html and "50" in html
    labels = [b.text for row in host.reply_markup.inline_keyboard for b in row]
    assert not any(word in label for label in labels for word in ("Исключения", "Задержки", "История", "Медиа"))
    assert not any(
        cb == "al_hist" or cb.startswith("al_delays")
        for row in host.reply_markup.inline_keyboard
        for b in row
        for cb in [b.callback_data.split(":")[-1]]
    )

    # Переключатели.
    await feed({"callback_query": _cb(f"pa:{GROUP}:al_toggle")})
    assert (await app.repo.get_group(GROUP)).mention_enabled is False
    await feed({"callback_query": _cb(f"pa:{GROUP}:al_toggle")})
    assert (await app.repo.get_group(GROUP)).mention_enabled is True
    await feed({"callback_query": _cb(f"pa:{GROUP}:al_cat")})
    assert (await app.repo.get_group(GROUP)).mention_category == "all"
    await feed({"callback_query": _cb(f"pa:{GROUP}:al_cat")})
    assert (await app.repo.get_group(GROUP)).mention_category == "active"

    # Личный доступ можно выдать обычному участнику, даже если его ранг ниже нужного.
    session.statuses[(GROUP, TGADMIN)] = "member"
    await app.repo.set_rank(GROUP, TGADMIN, Rank.MODERATOR, ADMIN, "Модератор")
    await feed({"callback_query": _cb(f"pa:{GROUP}:al_allow")})
    allowed_html = _edited_html(session)[-1]
    assert "Личного списка нет" not in allowed_html and "участник" in allowed_html.lower()
    await feed({"callback_query": _cb(f"pa:{GROUP}:al_allowadd")})
    await _private(world, ADMIN, str(TGADMIN))
    group = await app.repo.get_group(GROUP)
    assert TGADMIN in parse_allowed_ids(group.mention_allowed_ids)

    # Создание шаблона через панель: просто присылаем пост и название.
    await feed({"callback_query": _cb(f"pa:{GROUP}:al_tpladd")})
    prompt = _edited_html(session)[-1]
    assert "Пришлите пост" in prompt
    await _private(world, ADMIN, "🚨 Срочный сбор участников!\nВсе в голосовой чат")
    name_prompt = [c.text or "" for c in session.of(SendMessage) if c.chat_id == ADMIN]
    assert any("Пришлите название шаблона" in t for t in name_prompt)
    await _private(world, ADMIN, "Срочно")
    templates = await app.repo.list_mention_templates(GROUP)
    assert len(templates) == 1 and templates[0].name == "срочно"
    assert templates[0].title == "Срочно" and templates[0].body.startswith("🚨 Срочный сбор")

    mention_all._paused._data.clear()
    mark = len(session.calls)
    await feed(message(GROUP, ADMIN, "/all срочно идём сейчас"))
    call_slice = session.calls[mark:]
    sent_after = [c.text or "" for c in call_slice if isinstance(c, SendMessage) and c.chat_id == GROUP]
    sent_after += [c.rich_message.html for c in call_slice if isinstance(c, SendRichMessage) and c.chat_id == GROUP]
    joined = "\n".join(sent_after)
    assert "🚨" in joined and "Срочный сбор участников!" in joined and "Все в голосовой чат" in joined
    assert "идём сейчас" in joined
    assert "tg://user?id=501" in joined
    assert "tg://user?id=500" not in joined  # всё ещё отказ на 6 часов
    # История призывов больше не ведётся.
    assert await app.repo.list_mention_logs(GROUP, 10) == []


async def test_e2e_media_disabled_and_panel_permissions(world):
    session, app, feed, message = world
    mention_all._paused._data.clear()
    await app.repo.update_group(GROUP, mention_cooldown=0, mention_interval=0, mention_media_enabled=False)
    await app.repo.note_member(GROUP, 500, "Аня")
    await feed(_photo_msg(ADMIN, "/all тихо"))
    assert session.of(SendPhoto) == []
    sent = "\n".join([c.text or "" for c in session.of(SendMessage) if c.chat_id == GROUP])
    assert "tg://user?id=500" in sent and "тихо" in sent

    # Не-администратор не может открыть панель призывов.
    await feed({"callback_query": _cb(f"pa:{GROUP}:al", from_id=USER, message_id=7)})
    answers = session.of(AnswerCallbackQuery)
    assert answers and answers[-1].show_alert

    # Выключенные призывы: в группе отказ.
    await app.repo.update_group(GROUP, mention_enabled=False)
    await feed(message(GROUP, ADMIN, "/all"))
    sent = [c.text or "" for c in session.of(SendMessage) if c.chat_id == GROUP]
    assert any("выключены" in t for t in sent)
