"""Шифрование токенов персональных ботов без внешних зависимостей."""

from __future__ import annotations

import pytest

from bot.services.secretbox import TokenCipher, build_cipher, token_hash


TOKEN = "123456789:AAH-very-secret-token-value_1234567890"


def test_roundtrip_and_random_nonce():
    cipher = TokenCipher("master-key")
    a = cipher.encrypt(TOKEN)
    b = cipher.encrypt(TOKEN)
    assert a != b                     # nonce случайный
    assert TOKEN not in a             # открытого текста нет
    assert cipher.decrypt(a) == TOKEN
    assert cipher.decrypt(b) == TOKEN


def test_tamper_and_wrong_key_are_rejected():
    import base64

    cipher = TokenCipher("master-key")
    blob = cipher.encrypt(TOKEN)
    raw = bytearray(base64.urlsafe_b64decode(blob))
    raw[20] ^= 0x01                   # портим байт шифртекста
    broken = base64.urlsafe_b64encode(bytes(raw)).decode()
    with pytest.raises(ValueError):
        cipher.decrypt(broken)
    with pytest.raises(ValueError):
        TokenCipher("other-key").decrypt(blob)


def test_token_hash_is_stable_and_not_secret():
    h = token_hash(TOKEN)
    assert h == token_hash("  " + TOKEN + "  ")
    assert len(h) == 64
    assert TOKEN not in h


def test_fingerprint_is_keyed_and_verifiable():
    cipher = TokenCipher("master-key")
    fingerprint = cipher.fingerprint(TOKEN)
    assert len(fingerprint) == 64
    assert TOKEN not in fingerprint
    # Отпечаток зависит от ключа: без master-ключа догадку не проверить.
    assert fingerprint != TokenCipher("other-key").fingerprint(TOKEN)
    # Новый ключевой отпечаток и старый SHA-256 оба принимаются при проверке.
    assert cipher.verify_fingerprint(TOKEN, fingerprint)
    assert cipher.verify_fingerprint("  " + TOKEN + "  ", fingerprint)
    assert cipher.verify_fingerprint(TOKEN, token_hash(TOKEN))
    assert not cipher.verify_fingerprint(TOKEN, cipher.fingerprint("999:other"))
    assert not cipher.verify_fingerprint(TOKEN, "")


def test_missing_key_raises():
    with pytest.raises(RuntimeError):
        TokenCipher("", "")


def test_fallback_key_from_bot_token(monkeypatch):
    monkeypatch.delenv("BOT_TOKEN_CIPHER_KEY", raising=False)
    monkeypatch.setenv("BOT_TOKEN", "111:fallback")
    cipher = build_cipher()
    blob = cipher.encrypt(TOKEN)
    assert cipher.decrypt(blob) == TOKEN


def test_primary_key_wins_over_fallback(monkeypatch):
    baseline = TokenCipher("primary").encrypt(TOKEN)
    monkeypatch.setenv("BOT_TOKEN_CIPHER_KEY", "primary")
    monkeypatch.setenv("BOT_TOKEN", "111:fallback")
    assert build_cipher().decrypt(baseline) == TOKEN
