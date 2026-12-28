"""Бизнес-логика персональных ботов: проверка токена, оплата 310 Luna,
регистрация, безопасное хранение и возврат средств при сбое.

Токен никогда не пишется в логи. Дубли ищутся по ключевому HMAC-SHA256
отпечатку, а сам токен хранится только в зашифрованном виде
(services/secretbox.py).
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.exceptions import TelegramUnauthorizedError

log = logging.getLogger(__name__)

BOT_PRICE = 310  # Luna за создание одного персонального бота
_TOKEN_RE = re.compile(r"^\d{5,}:[A-Za-z0-9_-]{30,}$")
VALIDATION_TIMEOUT = 15


@dataclass(frozen=True)
class BotInfo:
    id: int
    username: str
    name: str


def main_bot_id(app) -> int:
    """ID основного бота Bina: main_bot_id, иначе ID текущего (тестовый контекст)."""
    main = getattr(app, "main_bot_id", None)
    if main is not None:
        return int(main)
    return int(getattr(app.gw, "bot_id", 0) or 0)


def is_main_bot_token(app, telegram_bot_id: int) -> bool:
    """Запрет добавлять/подменять токен основного бота как мультибота."""
    main = main_bot_id(app)
    if main and int(telegram_bot_id) == main:
        return True
    if getattr(app, "main_bot_id", None) is None:
        return int(telegram_bot_id) == int(getattr(app.gw, "bot_id", 0) or 0)
    return False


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
    if is_main_bot_token(app, info.id):
        result.error = "Это токен основного бота Bina — его нельзя добавить как мультибота."
        return result

    token = token.strip()
    digest = app.cipher.fingerprint(token)
    existing = await app.repo.get_personal_bot_by_token_hash(digest)
    if existing is not None:
        result.duplicate = True
        result.error = "Этот токен уже добавлен в Bina."
        return result
    existing_tg = await app.repo.get_personal_bot_by_telegram_id(info.id)
    if existing_tg is not None:
        result.duplicate = True
        result.error = "Этот бот уже добавлен в Bina."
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
        started = False
        try:
            started = await app.multibots.start_by_id(bot.id)
        except Exception as e:  # noqa: BLE001
            log.warning("Не удалось запустить персонального бота %s: %s", bot.id, type(e).__name__)
        if not started:
            log.warning("Персональный бот %s создан, но не запущен", bot.id)
            await _notify(app, owner_id, f"Бот @{info.username} создан, но не запустился. "
                                         "Откройте панель бота и журнал ошибок.")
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
    await app.repo.delete_bot_errors(bot_id)
    # Группы, которыми управлял только удалённый бот, освобождаем: иначе их
    # owner_bot_id навсегда указывал бы на несуществующего бота и ни основной,
    # ни новый персональный бот не смог бы подключить их заново.
    for group in await app.repo.list_groups():
        if group.owner_bot_id == bot.telegram_bot_id:
            await app.repo.delete_group(group.chat_id)
    log.info("Персональный бот %s удалён владельцем %s", bot_id, owner_id)
    return True, "Бот удалён из Bina и остановлен."


async def set_bot_active(app, owner_id: int, bot_id: int, active: bool) -> tuple[bool, str]:
    bot = await app.repo.get_personal_bot(bot_id)
    if bot is None or bot.owner_id != owner_id:
        return False, "Бот не найден."
    if not active:
        await app.repo.update_personal_bot(bot_id, is_active=False)
        if app.multibots is not None:
            try:
                await app.multibots.stop_by_id(bot_id)
            except Exception as e:  # noqa: BLE001
                log.warning("Остановка персонального бота %s: %s", bot_id, type(e).__name__)
        else:
            await app.repo.set_bot_runtime(bot_id, "stopped", stopped=True)
        return True, "Бот выключен."
    await app.repo.update_personal_bot(bot_id, is_active=True)
    if app.multibots is not None:
        try:
            started = await app.multibots.start_by_id(bot_id)
        except Exception as e:  # noqa: BLE001
            log.warning("Запуск персонального бота %s: %s", bot_id, type(e).__name__)
            started = False
        if not started:
            await app.repo.update_personal_bot(bot_id, is_active=False)
            fresh = await app.repo.get_personal_bot(bot_id)
            error = ((fresh.last_error if fresh is not None else None)
                     or "Не удалось запустить бота. Проверьте токен и журнал ошибок.")
            await app.repo.set_bot_runtime(bot_id, "error", error=error)
            return False, "Не удалось запустить бота. Проверьте токен и журнал ошибок."
    return True, "Бот включён."


async def change_personal_bot_token(app, owner_id: int, bot_id: int,
                                    new_token: str) -> tuple[bool, str]:
    """Безопасно заменить токен: проверка getMe → остановка → сохранение → запуск.

    Новый токен проверяется до остановки и записи. При сбое запуска старый
    токен не удаляется из БД, а новый остаётся сохранённым только если он
    прошёл проверку и успешно записан (повторный ввод поможет восстановить)."""
    bot = await app.repo.get_personal_bot(bot_id)
    if bot is None or bot.owner_id != owner_id:
        return False, "Бот не найден."
    if app.cipher is None:
        return False, "Шифрование токенов не настроено: задайте BOT_TOKEN_CIPHER_KEY в .env."
    new_token = (new_token or "").strip()
    info, error = await validate_token(new_token)
    if info is None:
        return False, error
    if is_main_bot_token(app, info.id):
        return False, "Это токен основного бота Bina."
    digest = app.cipher.fingerprint(new_token)
    duplicate = await app.repo.get_personal_bot_by_token_hash(digest)
    if duplicate is not None and duplicate.id != bot_id:
        return False, "Этот токен уже добавлен в Bina."
    by_tg = await app.repo.get_personal_bot_by_telegram_id(info.id)
    if by_tg is not None and by_tg.id != bot_id:
        return False, "Этот бот уже добавлен в Bina."
    if duplicate is not None and duplicate.id == bot_id and bot.bot_token_hash == digest:
        return False, "Этот токен уже установлен у бота."

    old = {
        "bot_token_hash": bot.bot_token_hash,
        "encrypted_token": bot.encrypted_token,
        "telegram_bot_id": bot.telegram_bot_id,
        "bot_username": bot.bot_username,
        "bot_name": bot.bot_name,
        "runtime_status": bot.runtime_status,
        "last_error": bot.last_error,
    }
    if app.multibots is not None:
        try:
            await app.multibots.stop_by_id(bot_id)
        except Exception:  # noqa: BLE001
            pass
    try:
        await app.repo.update_personal_bot(
            bot_id,
            bot_token_hash=digest,
            encrypted_token=app.cipher.encrypt(new_token),
            telegram_bot_id=info.id,
            bot_username=info.username,
            bot_name=info.name,
            last_error=None,
        )
        started = True
        if bot.is_active and app.multibots is not None:
            started = await app.multibots.start_by_id(bot_id)
        if not started:
            raise RuntimeError("не удалось запустить бота с новым токеном")
    except Exception as e:  # noqa: BLE001
        log.warning("Смена токена бота %s не удалась: %s", bot_id, type(e).__name__)
        # Возвращаем прежние данные, чтобы бот не остался с нерабочим токеном.
        try:
            await app.repo.update_personal_bot(bot_id, **old)
            if bot.is_active and app.multibots is not None:
                await app.multibots.start_by_id(bot_id)
        except Exception:  # noqa: BLE001
            pass
        return False, "Не удалось применить новый токен. Оставлен прежний токен."
    log.info("Токен персонального бота %s заменён владельцем %s", bot_id, owner_id)
    if bot.is_active:
        return True, "Токен заменён. Бот перезапущен с новым токеном."
    return True, "Токен заменён. Бот остаётся выключенным."


async def _notify(app, user_id: int, text: str) -> None:
    try:
        if await app.repo.has_started(user_id):
            await app.gw.send_message(user_id, text)
    except Exception:  # noqa: BLE001
        pass
