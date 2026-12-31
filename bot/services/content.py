"""Антимат и анти-18+: проверка текста без нейросетей (регулярные выражения, микросекунды).

Маскировка снимается тем же способом, что и в антирекламе: «х у й», «xуй» (латиница),
«х*й» → «хуй». Проверяются текст, подпись к медиа, имя канала, откуда переслали,
название и эмодзи набора стикеров, имена файлов видео/документов и названия аудио.

Картинки без подписи по содержимому не распознаются: для этого нужна нейросеть,
а она заметно нагружает сервер (см. README).
"""

from __future__ import annotations

import re

from aiogram.types import Message

from .ads import deobfuscate, normalize

# ---------- мат ----------
# Корни с границей слова или известной приставкой — чтобы не ловить «небо», «хлеб»,
# «ребёнок», «команда», «страхуй».
_PREFIX = r"(?:за|на|по|от|вы|до|раз|рас|у|при|пере|про|об|отъ|съ|въ|из|под|недо|вз|с|в|о)?"
_MAT = [
    r"\b\w*ху[йеёяюи]\w*",
    r"\b\w*пизд\w*",
    rf"\b{_PREFIX}ъ?[её]б(?:а|ал|ан|ат|ив|л|н|ну|ок|у|ут|ыв|ись|ищ|уч|ёт|ет|еш|ёш|о|и|я|ля|ли)\w*",
    rf"\b{_PREFIX}[её]б\b",
    r"\bбля(?:д|т|)\w*",
    r"\b\w*залуп\w*",
    r"\b\w*муд(?:ак|ил|ила|ило|ень|ня|озвон|ищ)\w*",
    # сука, суки, сукин; отдельно «сук» и «сучка/сучара» — без «сукно» и «сучок».
    r"\b\w*сук(?:а|и|е|у|ой|ам|ами|ах|ин)\w*",
    r"\bсук\b",
    r"\b\w*суч(?:ка|ки|ке|ку|кой|ар|ий|ь[яеи])\w*",
    # пидор/пидар/пидрила, педик (но не педикюр).
    r"\b\w*пид(?:ор|ар|рил|р)\w*",
    r"\b\w*педик\w*",
    r"\b\w*(?:гандон|гондон)\w*",
    # долбоёб, далбаёб.
    r"\b\w*д[оа]лб[оа][её]б\w*",
    r"\b\w*хер\w*",
    # Транслит: suka/cyka, pizda/pizdec, blyat/blyad, pidor, gandon, dolboeb, mudak, huy/xuy, ebat/ebal.
    r"\b(?:s+u+k+a|s+u+c+k+a|s+u+k+i|c+y+k+a|s+u+k+u)\w*",
    r"\b(?:p+i+z+d)\w*",
    r"\b(?:b+l+y+a?[dt]|b+l+y+a\b|b+l+y+a+d+)\w*",
    r"\b(?:p+i+d+o+r|p+i+d+a+r|p+i+d+r|p+e+d+i+k)\w*",
    r"\b(?:g+a+n+d+o+n|g+o+n+d+o+n)\w*",
    r"\b(?:d+o+l+b+o+e?b)\w*",
    r"\b(?:m+u+d+a+k|m+u+d+i+l)\w*",
    r"\b(?:h+u+y+|h+u+i+|x+u+y+)\w*",
    r"\b(?:na|po|za|u)?(?:h+u+y+|h+u+i+|x+u+y+)\w*",
    r"\b(?:za|na|po|u|vy|pere|raz|s|v|ot|do|pro|ob)?e+b+a(?:l|t)\w*",
    r"\b(?:za|na|po|u|vy|pere|raz|s|v)?e+b+i+s\w*",
    r"\bf+u+c+k+\w*",
    r"\bf[*#@]+ck\w*",
    r"\bf+a+c+k+\w*",
]
_MAT_RE = re.compile("|".join(_MAT), re.IGNORECASE)
# Обычные слова, внутри которых встречаются корни выше.
_MAT_EXCEPTIONS = re.compile(
    r"страху|застрах|подстрах|перестрах|хуэй|хулиган|хутор|хула|хули[гт]|чихуахуа|худ|хунта|"
    r"рубл|корабл|колебл|употребл|оскорбл|сабля|бляха|бляшк|ансамбл|скребл|теребл|"
    r"чебн|ебеня|ебров|ебтор|ебит|педикюр|педикул|pedikyur|pedikul|херсон|херувим|херес|херит|"
    r"себя|себе|веб\b",
    re.IGNORECASE,
)


# «х у й», «х.у.й» — три и больше одиночных букв через пробел или знак склеиваются.
_SPACED = re.compile(r"(?<!\w)(?:[а-яёa-z][ .\-_·•|]+){2,}[а-яёa-z](?!\w)", re.IGNORECASE)
# «х*й», «п*зда», «бл*ть» — звёздочки вместо букв в узнаваемых словах.
_STARRED = re.compile(
    r"\bх[*#@]+[йяеёюи]\w*|\bп[*#@]+зд\w*|\bпизд[*#@]\w*|\bп[иi][*#@]+д\w*|"
    r"\bбл[*#@]+[дт]\w*|\bбля[*#@]\w*|\bс[*#@]+к\w*|\bсу[*#@]+к\w*|"
    r"\b[её][*#@]+(?:ать|ал|ан|ут|ёт|ет)\w*",
    re.IGNORECASE,
)

# Кириллица → латиница: чтобы ловить смешанные написания («sukа», «пиздa»)
# и транслит, даже если в слове половина букв латинские.
_CYR_TO_LAT = str.maketrans(
    {
        "а": "a",
        "б": "b",
        "в": "v",
        "г": "g",
        "д": "d",
        "е": "e",
        "ё": "e",
        "ж": "zh",
        "з": "z",
        "и": "i",
        "й": "i",
        "к": "k",
        "л": "l",
        "м": "m",
        "н": "n",
        "о": "o",
        "п": "p",
        "р": "r",
        "с": "s",
        "т": "t",
        "у": "u",
        "ф": "f",
        "х": "h",
        "ц": "c",
        "ч": "ch",
        "ш": "sh",
        "щ": "sch",
        "ъ": "",
        "ы": "y",
        "ь": "",
        "э": "e",
        "ю": "yu",
        "я": "ya",
    }
)


def _variants(text: str) -> tuple[str, ...]:
    glued = _SPACED.sub(lambda m: re.sub(r"[ .\-_·•|]", "", m.group(0)), normalize(text))
    latin = deobfuscate(text).translate(_CYR_TO_LAT)
    return tuple(dict.fromkeys((normalize(text), deobfuscate(text), deobfuscate(glued), latin)))


def mat_word(text: str) -> str | None:
    """Первое матерное слово в тексте или None."""
    if not text:
        return None
    starred = _STARRED.search(normalize(text))
    if starred:
        return starred.group(0)
    for norm in _variants(text):
        for m in _MAT_RE.finditer(norm):
            word = m.group(0)
            if not _MAT_EXCEPTIONS.search(word):
                return word
    return None


def mask_mat(text: str) -> str:
    """Заменить мат звёздочками (для расшифровки голосовых): «бля» → «б**»."""

    def hide(m: re.Match) -> str:
        word = m.group(0)
        if _MAT_EXCEPTIONS.search(word):
            return word
        return word[0] + "*" * (len(word) - 1)

    return _MAT_RE.sub(hide, text)


# ---------- 18+ ----------
_NSFW_WORDS = [
    r"порн\w*",
    r"porn\w*",
    r"\bxxx\b",
    r"хентай\w*",
    r"hentai\w*",
    r"nsfw",
    r"onlyfans",
    r"онлифанс\w*",
    r"нюдс\w*",
    r"\bnudes?\b",
    r"эскорт\w*",
    r"проститу\w*",
    r"шлюх\w*",
    r"интим[- ]?услуг\w*",
    r"вебкам\w*",
    r"webcam\s*(?:girls?|model)",
    r"\bсекс[- ]?(?:видео|чат|знакомств\w*|услуг\w*)",
    r"\bсливы?\s+(?:фото|видео|нюдс\w*|интим\w*)",
    r"18\s*\+",
    r"🔞",
    r"rule\s?34",
    r"\bр34\b",
]
_NSFW_SITES = [
    "pornhub",
    "xvideos",
    "xnxx",
    "xhamster",
    "onlyfans",
    "chaturbate",
    "brazzers",
    "redtube",
    "youporn",
    "spankbang",
    "rule34",
    "nhentai",
    "e-hentai",
    "fansly",
    "stripchat",
    "bongacams",
    "camsoda",
]
_NSFW_RE = re.compile("|".join(_NSFW_WORDS), re.IGNORECASE)
_NSFW_SITE_RE = re.compile(r"(?:" + "|".join(re.escape(s) for s in _NSFW_SITES) + r")", re.IGNORECASE)


def nsfw_reason(text: str) -> str | None:
    """Почему текст 18+ («порно», «pornhub») или None."""
    if not text:
        return None
    site = _NSFW_SITE_RE.search(text)
    if site:
        return site.group(0).lower()
    for norm in dict.fromkeys((normalize(text), deobfuscate(text))):
        m = _NSFW_RE.search(norm)
        if m:
            return m.group(0).strip().lower()
    return None


def _thumb(obj) -> tuple[str, str] | None:
    thumb = getattr(obj, "thumbnail", None)
    if thumb is None:
        return None
    return thumb.file_id, thumb.file_unique_id


def media_thumbnail(message: Message) -> tuple[str, str] | None:
    """Превью видео/анимации/стикера: страховка, если видео не удалось декодировать."""
    for name in ("sticker", "video", "animation", "video_note"):
        media = getattr(message, name, None)
        if media is not None:
            return _thumb(media)
    return None


def media_info(message: Message) -> tuple[str, str, str, str, int | None] | None:
    """Файл для визуальной проверки: (file_id, unique_id, kind, mime, duration).

    kind — image или video. Для анимированных .tgs-стикеров проверяется
    статичное превью Telegram (ffmpeg Lottie не читает).
    """
    if message.photo:
        photo = message.photo[-1]
        return photo.file_id, photo.file_unique_id, "image", "image/jpeg", None
    if message.sticker is not None:
        sticker = message.sticker
        if sticker.is_animated:
            thumb = _thumb(sticker)
            if thumb is None:
                return None
            return thumb[0], thumb[1], "image", "image/webp", None
        if sticker.is_video:
            return sticker.file_id, sticker.file_unique_id, "video", "video/webm", None
        return sticker.file_id, sticker.file_unique_id, "image", "image/webp", None
    for name in ("video", "animation", "video_note"):
        media = getattr(message, name, None)
        if media is None:
            continue
        mime = getattr(media, "mime_type", None) or "video/mp4"
        return media.file_id, media.file_unique_id, "video", mime, getattr(media, "duration", None)
    return None


def message_text(message: Message) -> str:
    """Что проверяют антимат и 18+: текст или подпись, метаданные медиа, кнопки и пересылка."""
    parts = [message.text or message.caption or ""]
    origin = message.forward_origin
    chat = getattr(origin, "chat", None) or getattr(origin, "sender_chat", None)
    if chat is not None:
        parts += [chat.title or "", chat.username or ""]
    if message.sticker is not None:
        parts += [message.sticker.set_name or "", message.sticker.emoji or ""]
    for name in ("video", "animation", "document", "audio", "voice", "video_note"):
        media = getattr(message, name, None)
        if media is None:
            continue
        parts.append(getattr(media, "file_name", "") or "")
        if name == "audio":
            parts += [getattr(media, "title", "") or "", getattr(media, "performer", "") or ""]
    if message.reply_markup is not None and getattr(message.reply_markup, "inline_keyboard", None):
        for row in message.reply_markup.inline_keyboard:
            parts += [f"{b.text} {b.url or ''}" for b in row]
    for entity in message.entities or message.caption_entities or []:
        if entity.url:
            parts.append(entity.url)
    return "\n".join(p for p in parts if p)
