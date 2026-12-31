"""Расшифровка голосовых и кружков: внешний сервис распознавания речи (Whisper по API).

Сервер только скачивает файл (голосовое — ~100 КБ в минуту) и пересылает его в API,
распознавание идёт там. По умолчанию — Groq (бесплатный ключ на console.groq.com,
модель whisper-large-v3-turbo), подходит любой OpenAI-совместимый /audio/transcriptions.

Без ключа (STT_API_KEY) функция выключена и в панели не включается.
Ограничения: не длиннее STT_MAX_SECONDS, не больше STT_CONCURRENCY расшифровок
одновременно, очередь не длиннее QUEUE_LIMIT — лишнее пропускается, а не копится.
"""

from __future__ import annotations

import asyncio
import logging

import aiohttp

log = logging.getLogger(__name__)

QUEUE_LIMIT = 20
TIMEOUT = 60


class SpeechToText:
    def __init__(
        self,
        api_key: str,
        base_url: str,
        model: str,
        max_seconds: int = 300,
        concurrency: int = 2,
        language: str = "ru",
    ) -> None:
        self.api_key = api_key
        self.url = base_url.rstrip("/") + "/audio/transcriptions"
        self.model = model
        self.max_seconds = max_seconds
        self.language = language
        self._sem = asyncio.Semaphore(concurrency)
        self._waiting = 0
        self._session: aiohttp.ClientSession | None = None

    def fits(self, duration: int | None) -> bool:
        return duration is not None and 0 < duration <= self.max_seconds

    def busy(self) -> bool:
        return self._waiting >= QUEUE_LIMIT

    async def transcribe(self, audio: bytes, filename: str) -> str | None:
        """Текст или None (ошибка сервиса, пустая речь). Ошибки не выбрасываются."""
        if self.busy():
            return None
        self._waiting += 1
        try:
            async with self._sem:
                return await self._request(audio, filename)
        finally:
            self._waiting -= 1

    async def _request(self, audio: bytes, filename: str) -> str | None:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=TIMEOUT))
        form = aiohttp.FormData()
        form.add_field("file", audio, filename=filename)
        form.add_field("model", self.model)
        form.add_field("response_format", "json")
        if self.language:
            form.add_field("language", self.language)
        try:
            async with self._session.post(
                self.url, data=form, headers={"Authorization": f"Bearer {self.api_key}"}
            ) as r:
                if r.status != 200:
                    # Текст ответа может содержать часть запроса — в лог только код.
                    log.warning("Расшифровка: сервис ответил %s", r.status)
                    return None
                data = await r.json(content_type=None)
        except (TimeoutError, aiohttp.ClientError) as e:
            log.warning("Расшифровка: %s", type(e).__name__)
            return None
        text = (data.get("text") or "").strip() if isinstance(data, dict) else ""
        return text or None

    async def close(self) -> None:
        if self._session is not None:
            await self._session.close()
