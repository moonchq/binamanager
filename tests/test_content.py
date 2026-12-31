"""Антимат, анти-18+ и расшифровка голосовых."""

from __future__ import annotations

import asyncio
import datetime as dt

from aiogram.methods import AnswerCallbackQuery, DeleteMessage, SendMessage
from aiogram.types import CallbackQuery, Chat, Message, PhotoSize, Sticker, User, Video, Voice

from bot.handlers import group as group_handlers
from bot.services.content import mask_mat, mat_word, media_info, media_thumbnail, message_text, nsfw_reason
from bot.services.guard import Verdict
from bot.services.ranks import Rank

from . import test_e2e
from .conftest import ADMIN, CHANNEL, GROUP, USER

world = test_e2e.world  # общая фикстура


# ---------- распознавание ----------
def test_mat_found_and_masked_words():
    for text in (
        "пиздец",
        "заебал",
        "ну бля",
        "нахуй",
        "х у й",
        "xуй",
        "х*й",
        "ёб твою",
        "fuck it",
        "сука",
        "сучка",
        "сучий",
        "пидор",
        "пидарас",
        "педик",
        "гандон",
        "мудак",
        "мудила",
        "долбоёб",
        "далбаёб",
        "залупа",
        "херня",
        "ебанутый",
        "уёбок",
        "распиздяй",
        "suka",
        "sukа",
        "сyка",
        "cyka",
        "pizdec",
        "blyat",
        "pidor",
        "dolboeb",
        "f*ck",
        "с*ка",
        "пизд*ц",
        "бл*ть",
    ):
        assert mat_word(text), text


def test_ordinary_words_are_not_mat():
    for text in (
        "небо",
        "хлеб",
        "ребёнок",
        "команда",
        "застрахуй машину",
        "оскорбление",
        "рубля",
        "бляха ремня",
        "хулиган",
        "употреблять",
        "учебник",
        "сабля",
        "я и ты",
        "себя",
        "люби себя",
        "веб-сайт",
        "педикюр",
        "педикулёз",
        "сукно",
        "сучок",
        "херсон",
        "херувим",
        "мудрость",
        "два рубля",
        "колебание",
        "скребок",
    ):
        assert mat_word(text) is None, text


def test_mask_mat_keeps_ordinary_words():
    assert mask_mat("ну бля, застрахуй") == "ну б**, застрахуй"


def test_nsfw_text_and_sites():
    assert nsfw_reason("заходи на pornhub.com") == "pornhub"
    assert nsfw_reason("смотри порно тут")
    assert nsfw_reason("слив фото") and nsfw_reason("18+ видео")
    assert nsfw_reason("обычный текст") is None
    assert nsfw_reason("строго 18+") and nsfw_reason("🔞")
    assert nsfw_reason("сексуальное воспитание") is None


def test_media_metadata_is_checked():
    msg = Message(
        message_id=1,
        date=dt.datetime.now(),
        chat=Chat(id=GROUP, type="supergroup"),
        from_user=User(id=USER, is_bot=False, first_name="u"),
        video=Video(file_id="v", file_unique_id="vu", width=1, height=1, duration=1, file_name="porn_video.mp4"),
    )
    assert nsfw_reason(message_text(msg)).startswith("porn")
    # Фото без подписи: метаданных, по которым можно понять содержание, нет.
    photo = Message(
        message_id=2,
        date=dt.datetime.now(),
        chat=Chat(id=GROUP, type="supergroup"),
        from_user=User(id=USER, is_bot=False, first_name="u"),
        photo=[PhotoSize(file_id="p", file_unique_id="pu", width=1, height=1)],
    )
    assert nsfw_reason(message_text(photo)) is None


def test_video_sticker_has_no_duration_field():
    msg = Message(
        message_id=3,
        date=dt.datetime.now(),
        chat=Chat(id=GROUP, type="supergroup"),
        from_user=User(id=USER, is_bot=False, first_name="u"),
        sticker=Sticker(
            file_id="s",
            file_unique_id="su",
            type="regular",
            width=512,
            height=512,
            is_animated=False,
            is_video=True,
            set_name="porn_pack",
        ),
    )
    # У Sticker в Bot API нет duration: не должно быть AttributeError.
    assert media_info(msg) == ("s", "su", "video", "video/webm", None)
    assert nsfw_reason(message_text(msg)).startswith("porn")


def test_animated_sticker_uses_thumbnail_and_media_has_fallback():
    thumb = PhotoSize(file_id="th", file_unique_id="thu", width=32, height=32)
    msg = Message(
        message_id=4,
        date=dt.datetime.now(),
        chat=Chat(id=GROUP, type="supergroup"),
        from_user=User(id=USER, is_bot=False, first_name="u"),
        sticker=Sticker(
            file_id="a",
            file_unique_id="au",
            type="regular",
            width=512,
            height=512,
            is_animated=True,
            is_video=False,
            thumbnail=thumb,
        ),
    )
    # .tgs-анимацию ffmpeg не читает — проверяем статичное превью Telegram.
    assert media_info(msg) == ("th", "thu", "image", "image/webp", None)
    assert media_thumbnail(msg) == ("th", "thu")

    video = Video(
        file_id="v", file_unique_id="vu", width=10, height=10, duration=2, mime_type="video/mp4", thumbnail=thumb
    )
    video_msg = Message(
        message_id=5,
        date=dt.datetime.now(),
        chat=Chat(id=GROUP, type="supergroup"),
        from_user=User(id=USER, is_bot=False, first_name="u"),
        video=video,
    )
    assert media_info(video_msg) == ("v", "vu", "video", "video/mp4", 2)
    assert media_thumbnail(video_msg) == ("th", "thu")


# ---------- защита в группе ----------
async def _subscribed(env, user_id=USER):
    env.gw.set_status(CHANNEL, user_id, "member")


async def test_filters_off_by_default(env):
    await _subscribed(env)
    assert await env.send(text="ну бля") is Verdict.OK
    assert await env.send(text="порно тут") is Verdict.OK


async def test_mat_deleted_with_notice_and_journal(env):
    await _subscribed(env)
    await env.app.repo.update_group(GROUP, mat_enabled=True)
    assert await env.send(text="привет") is Verdict.OK
    assert await env.send(text="ну пиздец") is Verdict.BLOCKED_MAT
    assert env.gw.deleted == [(GROUP, 2)]
    notices = env.gw.sent_to(GROUP)
    assert len(notices) == 1 and "нельзя материться" in notices[0][1]
    # Второй мат сразу — удаляется, но без второго уведомления.
    assert await env.send(text="бля") is Verdict.BLOCKED_MAT
    assert len(env.gw.sent_to(GROUP)) == 1
    assert await env.app.repo.count_punishments(GROUP, "mat") == 2


async def test_nsfw_text_and_sticker_set(env):
    await _subscribed(env)
    await env.app.repo.update_group(GROUP, nsfw_enabled=True)
    assert await env.send(text="заходи на xvideos") is Verdict.BLOCKED_NSFW
    env.gw.sticker_titles["cute_cats"] = "Котики"
    env.gw.sticker_titles["anime_h"] = "Hentai pack"
    assert await env.send(sticker_set="cute_cats") is Verdict.OK
    assert await env.send(sticker_set="anime_h") is Verdict.BLOCKED_NSFW
    assert "18+" in env.gw.sent_to(GROUP)[0][1]


async def test_staff_and_trusted_not_filtered(env):
    await env.app.repo.update_group(GROUP, mat_enabled=True, nsfw_enabled=True)
    await _subscribed(env, ADMIN)
    assert await env.send(user_id=ADMIN, text="бля") is Verdict.OK
    await env.app.repo.set_rank(GROUP, USER, Rank.MODERATOR, ADMIN, name="Мод")
    await _subscribed(env)
    assert await env.send(text="бля") is Verdict.OK
    await env.app.repo.add_trusted(GROUP, 555, ADMIN)
    assert await env.send(user_id=555, text="порно") is Verdict.EXEMPT
    assert env.gw.deleted == []


async def test_unsubscribed_gets_subscription_notice_not_mat(env):
    await env.app.repo.update_group(GROUP, mat_enabled=True)
    assert await env.send(text="бля") is Verdict.BLOCKED_SUB


# ---------- панель ----------
def _cb(data: str, cid: str) -> dict:
    return {
        "callback_query": CallbackQuery(
            id=cid,
            from_user=User(id=ADMIN, is_bot=False, first_name="Админ"),
            chat_instance="x",
            data=data,
            message=Message(message_id=1, date=dt.datetime.now(), chat=Chat(id=ADMIN, type="private")),
        )
    }


async def test_panel_toggles(world):
    session, app, feed, _message = world
    await feed(_cb(f"pa:{GROUP}:tmat", "c1"))
    await feed(_cb(f"pa:{GROUP}:tnsfw", "c2"))
    group = await app.repo.get_group(GROUP)
    assert group.mat_enabled and group.nsfw_enabled
    # Без ключа распознавания расшифровку включить нельзя — объясняем почему.
    await feed(_cb(f"pa:{GROUP}:tvoice", "c3"))
    assert session.of(AnswerCallbackQuery)[-1].show_alert
    assert not (await app.repo.get_group(GROUP)).voice_text_enabled


# ---------- голосовые ----------
class FakeSpeech:
    def __init__(self, text: str | None) -> None:
        self.text = text
        self.calls = 0

    def fits(self, duration):
        return 0 < duration <= 300

    def busy(self):
        return False

    async def transcribe(self, audio: bytes, filename: str):
        self.calls += 1
        return self.text


def _voice(user_id: int, mid: int, duration: int = 5) -> dict:
    return {
        "message": Message(
            message_id=mid,
            date=dt.datetime.now(),
            chat=Chat(id=GROUP, type="supergroup", title="Группа"),
            from_user=User(id=user_id, is_bot=False, first_name="Вася"),
            voice=Voice(file_id="f1", file_unique_id="u1", duration=duration),
        )
    }


async def _run_voice(world, text, duration=5, enabled=True, mat=False):
    session, app, feed, _message = world
    session.statuses[(CHANNEL, USER)] = "member"
    app.speech = FakeSpeech(text)

    async def download(file, destination=None, **kw):
        destination.write(b"OggS")

    app.gw.bot.download = download
    await app.repo.update_group(GROUP, voice_text_enabled=enabled, mat_enabled=mat)
    await feed(_voice(USER, 900, duration))
    await asyncio.gather(*list(group_handlers._voice_tasks))
    replies = [m for m in session.of(SendMessage) if m.reply_parameters is not None]
    return app, replies


async def test_voice_is_transcribed_as_reply(world):
    _app, replies = await _run_voice(world, "привет всем")
    assert len(replies) == 1
    assert replies[0].reply_parameters.message_id == 900
    assert "привет всем" in replies[0].text and "<blockquote expandable>" in replies[0].text


async def test_voice_mat_is_masked_when_filter_on(world):
    _app, replies = await _run_voice(world, "ну бля", mat=True)
    assert "б**" in replies[0].text and "бля" not in replies[0].text


async def test_voice_off_or_too_long_is_skipped(world):
    app, replies = await _run_voice(world, "текст", enabled=False)
    assert replies == [] and app.speech.calls == 0


async def test_voice_too_long_is_skipped(world):
    app, replies = await _run_voice(world, "текст", duration=1000)
    assert replies == [] and app.speech.calls == 0


async def test_deleted_voice_is_not_transcribed(world):
    session, app, feed, _message = world
    app.speech = FakeSpeech("текст")
    await app.repo.update_group(GROUP, voice_text_enabled=True)
    await feed(_voice(USER, 901))  # не подписан — удаляется
    await asyncio.gather(*list(group_handlers._voice_tasks))
    assert session.of(DeleteMessage) and app.speech.calls == 0


async def test_speech_client_sends_form_and_reads_text():
    """Настоящий HTTP-запрос к локальному серверу вместо Groq."""
    from aiohttp import web

    from bot.services.speech import SpeechToText

    got = {}

    async def handle(request):
        form = await request.post()
        got["auth"] = request.headers.get("Authorization")
        got["model"] = form["model"]
        got["file"] = form["file"].file.read()
        if got["file"] == b"bad":
            return web.Response(status=500)
        return web.json_response({"text": " привет "})

    srv = web.Application()
    srv.router.add_post("/v1/audio/transcriptions", handle)
    runner = web.AppRunner(srv)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    stt = SpeechToText("key123", f"http://127.0.0.1:{port}/v1", "whisper-x")
    try:
        assert await stt.transcribe(b"OggS", "voice.ogg") == "привет"
        assert got == {"auth": "Bearer key123", "model": "whisper-x", "file": b"OggS"}
        assert await stt.transcribe(b"bad", "voice.ogg") is None  # ошибка сервиса — просто нет текста
    finally:
        await stt.close()
        await runner.cleanup()
    assert stt.fits(10) and not stt.fits(301) and not stt.fits(None)


async def test_edited_message_with_mat_is_deleted(world):
    session, app, feed, message = world
    session.statuses[(CHANNEL, USER)] = "member"
    await app.repo.update_group(GROUP, mat_enabled=True)
    msg = message(GROUP, USER, "привет")["message"]
    await feed({"message": msg})
    assert session.of(DeleteMessage) == []
    edited = msg.model_copy(update={"text": "привет, бля", "edit_date": 1})
    await feed({"edited_message": edited})
    assert [d.message_id for d in session.of(DeleteMessage)] == [msg.message_id]


# ---------- фото и видео: подпись проверяется, картинка — нет ----------
def _media(user: int, **fields) -> dict:
    return {
        "message": Message(
            message_id=777,
            date=dt.datetime.now(),
            chat=Chat(id=GROUP, type="supergroup", title="Группа"),
            from_user=User(id=user, is_bot=False, first_name="Вася"),
            **fields,
        )
    }


async def test_nsfw_photo_and_video_captions_are_deleted(world):
    session, app, feed, _message = world
    session.statuses[(CHANNEL, USER)] = "member"
    await app.repo.update_group(GROUP, nsfw_enabled=True)
    photo = [PhotoSize(file_id="p1", file_unique_id="pu1", width=10, height=10)]
    video = Video(file_id="v1", file_unique_id="vu1", width=10, height=10, duration=1)

    before = len(session.of(DeleteMessage))
    await feed(_media(USER, photo=photo, caption="порно тут"))
    assert len(session.of(DeleteMessage)) == before + 1

    await feed(_media(USER, video=video, caption="18+ видео"))
    assert len(session.of(DeleteMessage)) == before + 2

    # Без подписи содержимое картинки не распознаётся.
    await feed(_media(USER, photo=photo))
    assert len(session.of(DeleteMessage)) == before + 2


# ---------- проверка картинок через OpenAI Moderation ----------
class FakeVision:
    def __init__(self, verdict: bool | None) -> None:
        self.verdict = verdict
        self.calls: list[tuple[str, str]] = []

    async def nsfw(
        self, key: str, data: bytes, kind: str, mime: str = "image/jpeg", duration: int | None = None
    ) -> bool | None:
        self.calls.append((key, kind))
        return self.verdict


class SequenceVision(FakeVision):
    def __init__(self, verdicts: list[bool | None]) -> None:
        super().__init__(None)
        self.verdicts = list(verdicts)

    async def nsfw(
        self, key: str, data: bytes, kind: str, mime: str = "image/jpeg", duration: int | None = None
    ) -> bool | None:
        self.calls.append((key, kind))
        return self.verdicts[min(len(self.calls) - 1, len(self.verdicts) - 1)]


async def test_nsfw_image_is_checked_by_vision(env):
    await _subscribed(env)
    await env.app.repo.update_group(GROUP, nsfw_enabled=True)
    env.gw.files["photo1"] = b"jpeg-bytes"
    vision = FakeVision(True)
    env.app.guard.vision = vision

    verdict = await env.send(file_id="photo1", file_unique_id="u1", media_kind="image")

    assert verdict is Verdict.BLOCKED_NSFW
    assert vision.calls == [("u1", "image")]
    assert env.gw.deleted == [(GROUP, 1)]


async def test_clean_image_passes_and_no_key_means_no_download(env):
    await _subscribed(env)
    await env.app.repo.update_group(GROUP, nsfw_enabled=True)
    env.gw.files["photo1"] = b"jpeg-bytes"
    env.app.guard.vision = FakeVision(False)
    assert await env.send(file_id="photo1", file_unique_id="u1", media_kind="image") is Verdict.OK

    env.app.guard.vision = None
    assert await env.send(file_id="photo1", file_unique_id="u1", media_kind="image") is Verdict.OK
    assert env.gw.deleted == []


async def test_nsfw_video_is_checked_by_vision(env):
    await _subscribed(env)
    await env.app.repo.update_group(GROUP, nsfw_enabled=True)
    env.gw.files["video1"] = b"mp4-bytes"
    vision = FakeVision(True)
    env.app.guard.vision = vision

    verdict = await env.send(
        file_id="video1", file_unique_id="vu1", media_kind="video", media_mime="video/mp4", media_duration=2
    )

    assert verdict is Verdict.BLOCKED_NSFW
    assert vision.calls == [("vu1", "video")]
    assert env.gw.deleted == [(GROUP, 1)]


async def test_nsfw_video_falls_back_to_thumbnail(env):
    await _subscribed(env)
    await env.app.repo.update_group(GROUP, nsfw_enabled=True)
    env.gw.files["thumb1"] = b"webp-bytes"
    vision = FakeVision(True)
    env.app.guard.vision = vision

    verdict = await env.send(
        file_id="missing-video", file_unique_id="vu2", media_kind="video", thumb_file_id="thumb1", thumb_unique_id="tu1"
    )

    assert verdict is Verdict.BLOCKED_NSFW
    # Видео скачать не удалось — проверяется превью как картинка.
    assert vision.calls == [("tu1", "image")]
    assert env.gw.deleted == [(GROUP, 1)]


async def test_nsfw_video_failure_then_thumbnail_nsfw(env):
    await _subscribed(env)
    await env.app.repo.update_group(GROUP, nsfw_enabled=True)
    env.gw.files["video2"] = b"broken-video"
    env.gw.files["thumb2"] = b"webp-bytes"
    vision = SequenceVision([None, True])
    env.app.guard.vision = vision

    verdict = await env.send(
        file_id="video2", file_unique_id="vu3", media_kind="video", thumb_file_id="thumb2", thumb_unique_id="tu2"
    )

    assert verdict is Verdict.BLOCKED_NSFW
    assert vision.calls == [("vu3", "video"), ("tu2", "image")]


def test_vision_scores_thresholds():
    from bot.services.vision import is_nsfw_scores

    assert is_nsfw_scores({"sexual": 0.9})
    assert not is_nsfw_scores({"sexual": 0.3})
    assert is_nsfw_scores({"sexual": 0.0, "sexual/minors": 0.2})
    assert not is_nsfw_scores({})


async def test_vision_cache_avoids_repeat_requests():
    from bot.services.vision import VisionModerator

    calls = []

    async def fake_image(data, mime="image/jpeg"):
        calls.append(data)
        return True

    vision = VisionModerator("key")
    vision._image = fake_image  # type: ignore[method-assign]
    assert await vision.nsfw("same", b"x", "image") is True
    assert await vision.nsfw("same", b"x", "image") is True
    assert len(calls) == 1


async def test_vision_failure_is_not_cached():
    from bot.services.vision import VisionModerator

    calls = []

    async def failing_image(data, mime="image/jpeg"):
        calls.append(data)

    vision = VisionModerator("key")
    vision._image = failing_image  # type: ignore[method-assign]
    assert await vision.nsfw("retry", b"x", "image") is None
    assert await vision.nsfw("retry", b"x", "image") is None
    assert len(calls) == 2


async def test_video_frames_are_extracted(tmp_path):
    import shutil
    import subprocess

    from bot.services.vision import _video_frames

    if not shutil.which("ffmpeg"):
        return
    src = tmp_path / "sample.mp4"
    await asyncio.to_thread(
        subprocess.run,
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=red:s=64x64:d=2",
            "-pix_fmt",
            "yuv420p",
            "-y",
            str(src),
        ],
        check=True,
    )
    frames = await _video_frames(src.read_bytes(), 2)
    assert frames and frames[0][:2] == b"\xff\xd8"


async def test_vision_video_checks_extracted_frames(tmp_path):
    import shutil
    import subprocess

    from bot.services.vision import VisionModerator

    if not shutil.which("ffmpeg"):
        return
    src = tmp_path / "sample.mp4"
    await asyncio.to_thread(
        subprocess.run,
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=red:s=64x64:d=2",
            "-pix_fmt",
            "yuv420p",
            "-y",
            str(src),
        ],
        check=True,
    )
    calls = []

    async def fake_image(data, mime="image/jpeg"):
        calls.append((data[:2], mime))
        return True

    vision = VisionModerator("key")
    vision._image = fake_image  # type: ignore[method-assign]
    result = await vision.nsfw("vid", src.read_bytes(), "video", "video/mp4", 2)
    assert result is True
    assert calls and all(prefix == b"\xff\xd8" and mime == "image/jpeg" for prefix, mime in calls)


async def test_photo_without_caption_is_checked_when_vision_on(world):
    session, app, feed, _message = world
    session.statuses[(CHANNEL, USER)] = "member"
    await app.repo.update_group(GROUP, nsfw_enabled=True)
    app.vision = FakeVision(True)
    app.guard.vision = app.vision

    async def download(file_id: str) -> bytes:
        return b"jpeg-bytes"

    app.gw.download_file = download  # type: ignore[method-assign]
    before = len(session.of(DeleteMessage))
    photo = [PhotoSize(file_id="p2", file_unique_id="pu2", width=10, height=10)]
    await feed(_media(USER, photo=photo))

    assert len(session.of(DeleteMessage)) == before + 1
    assert app.vision.calls == [("pu2", "image")]


async def test_video_and_animated_sticker_are_checked_from_message(world):
    session, app, feed, _message = world
    session.statuses[(CHANNEL, USER)] = "member"
    await app.repo.update_group(GROUP, nsfw_enabled=True)
    app.vision = FakeVision(True)
    app.guard.vision = app.vision

    async def download(file_id: str) -> bytes:
        return b"media-bytes"

    app.gw.download_file = download  # type: ignore[method-assign]
    before = len(session.of(DeleteMessage))

    video = Video(file_id="v3", file_unique_id="vu4", width=10, height=10, duration=2, mime_type="video/mp4")
    await feed(_media(USER, video=video))
    assert len(session.of(DeleteMessage)) == before + 1
    assert app.vision.calls[-1] == ("vu4", "video")

    thumb = PhotoSize(file_id="th3", file_unique_id="thu3", width=32, height=32)
    sticker = Sticker(
        file_id="a3",
        file_unique_id="au3",
        type="regular",
        width=512,
        height=512,
        is_animated=True,
        is_video=False,
        thumbnail=thumb,
    )
    await feed(_media(USER, sticker=sticker))
    assert len(session.of(DeleteMessage)) == before + 2
    assert app.vision.calls[-1] == ("thu3", "image")
