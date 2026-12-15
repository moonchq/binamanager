"""Защищённое хранение секретов (токенов персональных ботов).

Без внешних зависимостей: аутентифицированное шифрование на stdlib.
Схема encrypt-then-MAC:
  * ключ шифрования и ключ MAC выводятся из master-ключа через HMAC-SHA256;
  * гамма — HMAC-SHA256(counter) (CTR-подобный поток);
  * шифртекст = plaintext XOR гамма;
  * тег = HMAC-SHA256(mac_key, nonce || ciphertext), проверяется compare_digest.

Master-ключ берётся из BOT_TOKEN_CIPHER_KEY (.env). Если он не задан, ключ
выводится из BOT_TOKEN — при этом токены всё равно не хранятся в открытом
виде, но смена BOT_TOKEN сделает старые секреты нечитаемыми.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os

TAG_SIZE = 32
NONCE_SIZE = 16


def _derive(master: bytes, label: bytes) -> bytes:
    return hmac.new(master, label, hashlib.sha256).digest()


def token_hash(token: str) -> str:
    """Стабильный отпечаток токена для проверки дублей (без секрета внутри).

    Оставлен для совместимости и для случаев, когда master-ключ недоступен.
    В рабочем коде используется ключевой отпечаток TokenCipher.fingerprint():
    по одной базе нельзя проверить догадку о токене без ключа шифрования."""
    return hashlib.sha256(token.strip().encode("utf-8")).hexdigest()


class TokenCipher:
    def __init__(self, master_key: str | None = None, fallback: str | None = None) -> None:
        raw = (master_key or "").strip()
        if not raw:
            base = (fallback or "").strip()
            if not base:
                raise RuntimeError(
                    "Нет ключа шифрования токенов: задайте BOT_TOKEN_CIPHER_KEY в .env"
                )
            # Детерминированный ключ из BOT_TOKEN: не открытый текст, но лучше задать свой.
            raw = hashlib.sha256(("bina:" + base).encode("utf-8")).hexdigest()
        self._master = hashlib.sha256(raw.encode("utf-8")).digest()
        self._enc_key = _derive(self._master, b"bina-enc")
        self._mac_key = _derive(self._master, b"bina-mac")
        self._id_key = _derive(self._master, b"bina-token-id")

    def fingerprint(self, token: str) -> str:
        """Ключевой HMAC-SHA256 отпечаток токена.

        В БД попадает только он: по нему можно найти дубль, но нельзя
        восстановить токен или проверить его без master-ключа."""
        normalized = token.strip().encode("utf-8")
        return hmac.new(self._id_key, normalized, hashlib.sha256).hexdigest()

    def verify_fingerprint(self, token: str, fingerprint: str) -> bool:
        """Совпадает ли токен с сохранённым отпечатком (constant-time).

        Поддерживает старые строки с обычным SHA-256: они могли остаться
        от предыдущих версий, новые боты всегда пишут ключевой отпечаток."""
        if not fingerprint:
            return False
        current = self.fingerprint(token)
        legacy = token_hash(token)
        return (hmac.compare_digest(current, fingerprint)
                or hmac.compare_digest(legacy, fingerprint))

    def _keystream(self, nonce: bytes, size: int) -> bytes:
        out = bytearray()
        counter = 0
        while len(out) < size:
            block = hmac.new(self._enc_key, nonce + counter.to_bytes(8, "big"), hashlib.sha256).digest()
            out.extend(block)
            counter += 1
        return bytes(out[:size])

    def encrypt(self, plaintext: str) -> str:
        data = plaintext.encode("utf-8")
        nonce = os.urandom(NONCE_SIZE)
        stream = self._keystream(nonce, len(data))
        cipher = bytes(a ^ b for a, b in zip(data, stream))
        tag = hmac.new(self._mac_key, nonce + cipher, hashlib.sha256).digest()
        return base64.urlsafe_b64encode(nonce + cipher + tag).decode("ascii")

    def decrypt(self, blob: str) -> str:
        raw = base64.urlsafe_b64decode(blob.encode("ascii"))
        if len(raw) < NONCE_SIZE + TAG_SIZE:
            raise ValueError("Повреждённый секрет")
        nonce, cipher, tag = raw[:NONCE_SIZE], raw[NONCE_SIZE:-TAG_SIZE], raw[-TAG_SIZE:]
        expected = hmac.new(self._mac_key, nonce + cipher, hashlib.sha256).digest()
        if not hmac.compare_digest(tag, expected):
            raise ValueError("Секрет повреждён или ключ шифрования изменён")
        stream = self._keystream(nonce, len(cipher))
        return bytes(a ^ b for a, b in zip(cipher, stream)).decode("utf-8")


def build_cipher() -> TokenCipher:
    return TokenCipher(
        master_key=os.getenv("BOT_TOKEN_CIPHER_KEY", ""),
        fallback=os.getenv("BOT_TOKEN", ""),
    )
