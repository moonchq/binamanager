"""Проверка картинок и видео на 18+ через OpenAI Moderation.

Endpoint бесплатный, модель `omni-moderation-latest` принимает и текст, и картинки.
Сервер скачивает фото/стикер или вытаскивает 2–3 кадра из видео через ffmpeg и
отправляет их в API. Без ключа (OPENAI_API_KEY) проверка выключена: работают
только текст, подписи и метаданные.

Результат кэшируется по file_unique_id: один и тот же стикер не проверяется
повторно. Ошибки API не блокируют сообщение (fail-open) и не кэшируются.
"""

from __future__ import annotations

import asyncio
import base64
import logging
import shutil
import tempfile
from pathlib import Path

import aiohttp

from .cache import TTLCache

log = logging.getLogger(__name__)

URL = "https://api.openai.com/v1/moderations"
TIMEOUT = 8
CACHE_TTL = 7 * 86400
MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_VIDEO_BYTES = 20 * 1024 * 1024
VIDEO_TIMEOUT = 10
FRAME_WIDTH = 640
CONCURRENCY = 2


def is_nsfw_scores(scores: dict, threshold: float = 0.5) -> bool:
    """Категории OpenAI: sexual — по порогу, sexual/minors — блок всегда."""

    def score(name: str) -> float:
        try:
            return float(scores.get(name) or 0)
        except (TypeError, ValueError):
            return 0.0

    return score("sexual/minors") >= 0.05 or score("sexual") >= threshold


class VisionModerator:
    def __init__(self, api_key: str, model: str = "omni-moderation-latest", threshold: float = 0.5) -> None:
        self.api_key = api_key
        self.model = model
        self.threshold = threshold
        self._cache: TTLCache[bool] = TTLCache(max_size=20_000)
        self._sem = asyncio.Semaphore(CONCURRENCY)
        self._session: aiohttp.ClientSession | None = None

    async def nsfw(
        self, key: str, data: bytes, kind: str, mime: str = "image/jpeg", duration: int | None = None
    ) -> bool | None:
        """True — 18+, False — чисто, None — проверить не удалось
        (нет ffmpeg, битый файл, ошибка API). None не кэшируется."""
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        async with self._sem:
            result = await self._check(data, kind, mime, duration)
        if result is not None:
            self._cache.set(key, result, CACHE_TTL)
        return result

    async def _check(self, data: bytes, kind: str, mime: str, duration: int | None) -> bool | None:
        if kind == "video":
            if len(data) > MAX_VIDEO_BYTES:
                return None
            frames = await _video_frames(data, duration)
            if not frames:
                return None
            results = [await self._image(frame) for frame in frames]
            if any(r is True for r in results):
                return True
            return False if all(r is False for r in results) else None
        return await self._image(data, mime)

    async def _image(self, data: bytes, mime: str = "image/jpeg") -> bool | None:
        if not data or len(data) > MAX_IMAGE_BYTES:
            return None
        payload = {
            "model": self.model,
            "input": [
                {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{base64.b64encode(data).decode()}"}}
            ],
        }
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=TIMEOUT))
        try:
            async with self._session.post(URL, json=payload, headers={"Authorization": f"Bearer {self.api_key}"}) as r:
                if r.status != 200:
                    log.warning("Проверка 18+: OpenAI ответил %s", r.status)
                    return None
                answer = await r.json(content_type=None)
        except (TimeoutError, aiohttp.ClientError) as e:
            log.warning("Проверка 18+: %s", type(e).__name__)
            return None
        try:
            scores = answer["results"][0].get("category_scores") or {}
        except (KeyError, IndexError, TypeError):
            log.warning("Проверка 18+: неожиданный ответ OpenAI")
            return None
        return is_nsfw_scores(scores, self.threshold)

    async def close(self) -> None:
        if self._session is not None:
            await self._session.close()


async def _video_frames(data: bytes, duration: int | None) -> list[bytes]:
    """2–3 кадра из видео (10%, 50%, 90%). Пусто — ffmpeg недоступен или файл битый."""
    ffmpeg = shutil.which("ffmpeg")
    if not data or ffmpeg is None:
        return []
    seconds = max(1, int(duration or 3))
    points = sorted({max(0.0, seconds * p) for p in (0.1, 0.5, 0.9)})
    frames: list[bytes] = []
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "video"
        src.write_bytes(data)
        for i, point in enumerate(points):
            out = Path(tmp) / f"frame{i}.jpg"
            cmd = [
                ffmpeg,
                "-nostdin",
                "-v",
                "error",
                "-ss",
                f"{point:.2f}",
                "-i",
                str(src),
                "-frames:v",
                "1",
                "-vf",
                f"scale={FRAME_WIDTH}:-2",
                "-q:v",
                "3",
                str(out),
            ]
            try:
                proc = await asyncio.create_subprocess_exec(
                    *cmd,
                    stdin=asyncio.subprocess.DEVNULL,
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL,
                )
                try:
                    await asyncio.wait_for(proc.wait(), timeout=VIDEO_TIMEOUT)
                except TimeoutError:
                    proc.kill()
                    await proc.wait()
                    continue
            except OSError:
                return frames
            if out.exists():
                frames.append(out.read_bytes())
    return frames
