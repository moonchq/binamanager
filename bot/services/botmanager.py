"""Бизнес-логика персональных ботов: проверка токена, оплата 310 Luna,
регистрация, безопасное хранение и возврат средств при сбое.

Токен никогда не пишется в логи. Сравнение дублей идёт по SHA-256-отпечатку,
а сам токен хранится только в зашифрованном виде (services/secretbox.py).
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.exceptions import TelegramUnauthorizedError

from .secretbox import token_hash

log = logging.getLogger(__name__)

BOT_PRICE = 310  # Luna за создание одного персонального бота
_TOKEN_RE = re.compile(r"^\d{5,}:[A-Za-z0-9_-]{30,}$")
VALIDATION_TIMEOUT = 15


@dataclass(frozen=True)
class BotInfo:
    id: int
    username: str
    name: str


@dataclass
class CreateResult:
    ok: bool = False
    duplicate: bool = False
    insufficient: bool = False
    error: str = ""
    bot_id: int | None = None
    info: BotInfo | None = None


async def validate_token(token: str) -> tuple[BotInfo | None, str]:
    """Проверить токен через Telegram Bot API. (инфо, текст ошибки)."""
    token = (token or "").strip()
    if not _TOKEN_RE.match(token):
        return None, "Неверный формат токена. Скопируйте его из @BotFather целиком."
    bot = Bot(token, default=DefaultBotProperties(parse_mode="HTML"))
    try:
        me = await bot.get_me()
    except TelegramUnauthorizedError:
        return None, "Telegram не принял токен. Проверьте, что бот не удалён и токен скопирован верно."
    except Exception as e:  # noqa: BLE001 — сеть/таймаут: не раскрываем токен
        log.warning("Проверка токена бота: %s", type(e).__name__)
        return None, "Не удалось связаться с Telegram. Попробуйте ещё раз через минуту."
    finally:
        try:
            await bot.session.close()
        except Exception:  # noqa: BLE001
            pass
    if not me.is_bot or not me.username:
        return None, "Это не токен бота."
    return BotInfo(id=me.id, username=me.username, name=me.first_name or me.username), ""


async def _refund(app, user_id: int, amount: int, external_id: str, reason: str) -> bool:
    try:
        return await app.repo.luna_credit(user_id, amount, "bot_refund", reason=reason, external_id=external_id)
    except Exception as e:  # noqa: BLE001
        log.error("Возврат Luna %s для %s не удался: %s", amount, user_id, type(e).__name__)
        return False


async def create_personal_bot(
    app,
    owner_id: int,
    token: str,
    description: str | None = None,
) -> CreateResult:
    result = CreateResult()
    if app.cipher is None:
        result.error = "Шифрование токенов не настроено: задайте BOT_TOKEN_CIPHER_KEY в .env."
        return result

    info, error = await validate_token(token)
    if info is None:
        result.error = error
        return result
    result.info = info

    token = token.strip()
    digest = token_hash(token)
    existing = await app.repo.get_personal_bot_by_token_hash(digest)
    if existing is not None:
        result.duplicate = True
        result.error = "Этот токен уже добавлен в Bina."
        return result

    external_base = f"botcreate:{owner_id}:{digest}"
    attempt = await app.repo.count_bot_transactions_by_external_prefix(external_base + ":") + 1
    external_id = f"{external_base}:{attempt}"
    # Мгновенная защита от двойного клика и параллельных запросов.
    if await app.repo.get_bot_transaction_by_external_id(external_id) is not None:
        result.duplicate = True
        result.error = "Создание этого бота уже было запрошено."
        return result

    balance = await app.repo.luna_balance(owner_id)
    if balance < BOT_PRICE:
        result.insufficient = True
        result.error = f"Нужно {BOT_PRICE} Luna, а на балансе {balance}."
        return result

    tx = await app.repo.create_bot_transaction(
        owner_id, -BOT_PRICE, "bot_creation", external_id=external_id, status="pending",
        metadata=f'{{"bot_username": "{info.username}"}}',
    )
    charged, repeated = await app.repo.luna_debit_external(
        owner_id, BOT_PRICE, "bot_creation",
        reason=f"Создание бота @{info.username}", external_id=external_id,
    )
    if repeated:
        result.duplicate = True
        result.error = "Списание уже выполнено — бот создаётся."
        return result
    if not charged:
        await app.repo.update_bot_transaction(tx.id, status="failed")
        result.insufficient = True
        result.error = f"Нужно {BOT_PRICE} Luna, а на балансе {balance}."
        return result

    try:
        encrypted = app.cipher.encrypt(token)
        bot = await app.repo.create_personal_bot(
            owner_id=owner_id,
            bot_token_hash=digest,
            bot_name=info.name,
            bot_username=info.username,
            encrypted_token=encrypted,
            telegram_bot_id=info.id,
            description=description,
        )
    except Exception as e:  # noqa: BLE001 — любой сбой после списания: возврат
        log.error("Создание бота не удалось после списания: %s", type(e).__name__)
        await _refund(app, owner_id, BOT_PRICE, f"botrefund:{digest}:{tx.id}",
                      f"Возврат за бота @{info.username}: технический сбой")
        await app.repo.update_bot_transaction(tx.id, status="refunded")
        result.error = "Не удалось сохранить бота. Luna возвращены на баланс."
        return result

    await app.repo.update_bot_transaction(tx.id, status="completed", bot_id=bot.id)
    # Пробуем сразу поднять бота; ошибка не отменяет регистрацию.
    if app.multibots is not None:
        try:
            await app.multibots.start_by_id(bot.id)
        except Exception as e:  # noqa: BLE001
            log.warning("Не удалось запустить персонального бота %s: %s", bot.id, type(e).__name__)
            await _notify(app, owner_id, f"Бот @{info.username} создан, но не запустился. "
                                         "Владелец Bina увидит ошибку в журнале.")
    result.ok = True
    result.bot_id = bot.id
    log.info("Создан персональный бот %s (@%s) для %s за %s Luna", bot.id, info.username, owner_id, BOT_PRICE)
    return result


async def delete_personal_bot(app, owner_id: int, bot_id: int) -> tuple[bool, str]:
    bot = await app.repo.get_personal_bot(bot_id)
    if bot is None or bot.owner_id != owner_id:
        return False, "Бот не найден."
    if app.multibots is not None:
        try:
            await app.multibots.stop_by_id(bot_id)
        except Exception:  # noqa: BLE001
            pass
    await app.repo.delete_personal_bot(bot_id)
    await app.repo.delete_bot_groups(bot_id)
    log.info("Персональный бот %s удалён владельцем %s", bot_id, owner_id)
    return True, "Бот удалён из Bina и остановлен."


async def set_bot_active(app, owner_id: int, bot_id: int, active: bool) -> tuple[bool, str]:
    bot = await app.repo.get_personal_bot(bot_id)
    if bot is None or bot.owner_id != owner_id:
        return False, "Бот не найден."
    await app.repo.update_personal_bot(bot_id, is_active=active)
    if app.multibots is not None:
        try:
            if active:
                await app.multibots.start_by_id(bot_id)
            else:
                await app.multibots.stop_by_id(bot_id)
        except Exception as e:  # noqa: BLE001
            log.warning("Переключение персонального бота %s: %s", bot_id, type(e).__name__)
            return False, "Бот сохранён, но не удалось изменить состояние запуска. Проверьте токен."
    return True, "Бот включён." if active else "Бот выключен."


async def _notify(app, user_id: int, text: str) -> None:
    try:
        if await app.repo.has_started(user_id):
            await app.gw.send_message(user_id, text)
    except Exception:  # noqa: BLE001
        pass
