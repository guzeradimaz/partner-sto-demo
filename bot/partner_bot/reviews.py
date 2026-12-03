"""Помощник ответов на отзывы: мастер вставляет текст отзыва - бот предлагает 2 вежливых ответа
от имени СТО. Без выдуманных фактов: не обещаем того, чего нет, не спорим с клиентом.

Режимы:
  * ANTHROPIC_API_KEY задан -> Claude через официальный SDK `anthropic` (модель из config.json);
  * иначе (или при любой ошибке API) -> шаблоны по ключевым словам.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass

from .config import Config

log = logging.getLogger(__name__)

SYSTEM_PROMPT = """Ты помогаешь владельцу автосервиса ответить на отзыв клиента в Google Картах.
Пиши по-русски, от имени сервиса («мы»), вежливо и коротко: 2-4 предложения.

Правила:
- Не выдумывай факты: никаких причин, имён, дат, скидок, «уже исправили», которых нет в отзыве или в данных ниже.
- Не спорь с клиентом и не перекладывай вину.
- Если клиент недоволен - извинись за конкретное неудобство из отзыва.
- Пригласи связаться: телефон сервиса из данных ниже.
- Онлайн-запись на точное время упоминай только как предложение («если удобно, можно записаться онлайн»), а не как решённую проблему.
- Без длинных тире, только обычный дефис. Без эмодзи.

Верни ровно JSON без пояснений: {"variants": ["вариант 1", "вариант 2"]}.
Вариант 1 - сдержанный и короткий. Вариант 2 - теплее и чуть подробнее."""


@dataclass
class Suggestion:
    mode: str  # "ai" | "template"
    variants: list[str]


# ---------- шаблоны ----------
TOPICS = [
    ("wait", r"жд|прожд|очеред|толп|балаган|опозд|час[ау]?\b|долго|19:00|время", "долгое ожидание и неразбериху с очередью"),
    ("price", r"дорог|цен|переплат|счёт|счет|навязал", "вопрос с ценой"),
    ("quality", r"не почини|сломал|опять|снова|плохо сделал|некачеств|брак", "результат ремонта"),
    ("rude", r"хам|груб|нахам|не отвеча|игнор", "общение с нами"),
]


def detect_topic(text: str) -> tuple[str, str]:
    t = text.lower()
    for key, pat, phrase in TOPICS:
        if re.search(pat, t):
            return key, phrase
    return "other", "неудачный визит"


def _positive(text: str) -> bool:
    t = text.lower()
    return bool(re.search(r"спасиб|рекоменд|отличн|быстро сделал|всё супер|все супер|молодц", t)) and not re.search(
        r"не рекоменд|ужас|уехал|никогда", t)


def template_replies(text: str, cfg: Config) -> list[str]:
    phone = cfg.business["phone"]
    if _positive(text):
        return [
            "Спасибо за отзыв! Рады, что всё получилось. Будем ждать вас снова.",
            f"Спасибо, что нашли время написать! Нам важно, что вы довольны. "
            f"Если что-то понадобится, звоните: {phone}.",
        ]
    key, phrase = detect_topic(text)
    if key == "wait":
        v1 = (f"Простите за ожидание и неразбериху у сервиса - так быть не должно. "
              f"Позвоните нам, пожалуйста, по номеру {phone}, разберёмся и подберём удобное время.")
        v2 = ("Нам очень жаль, что вы потратили время и уехали без ремонта. Спасибо, что написали об этом прямо. "
              f"Будем рады, если дадите нам ещё шанс: позвоните по номеру {phone}, "
              "а если удобно, можно записаться онлайн на конкретное время.")
    else:
        upset = {"price": "вопрос с ценой вас расстроил", "quality": "результат ремонта вас расстроил",
                 "rude": "общение с нами вас расстроило"}.get(key, "визит к нам вас расстроил")
        v1 = (f"Извините за {phrase}. Позвоните нам, пожалуйста, по номеру {phone} - "
              "хотим разобраться в ситуации.")
        v2 = (f"Спасибо, что написали. Нам жаль, что {upset}. Расскажите подробности по телефону {phone}, "
              "постараемся всё решить. Если удобно, можно записаться онлайн на точное время.")
    return [v1, v2]


# ---------- Claude ----------
def _parse_variants(raw: str) -> list[str]:
    m = re.search(r"\{.*\}", raw, re.S)
    data = json.loads(m.group(0) if m else raw)
    vs = [str(v).strip().replace("—", "-").replace("–", "-") for v in data["variants"] if str(v).strip()]
    if len(vs) < 2:
        raise ValueError("expected 2 variants")
    return vs[:2]


def make_client(cfg: Config):
    """AsyncAnthropic-клиент или None, если ключа нет."""
    if not cfg.anthropic_key:
        return None
    from anthropic import AsyncAnthropic

    return AsyncAnthropic(api_key=cfg.anthropic_key)


async def ai_replies(text: str, cfg: Config, client) -> list[str]:
    b = cfg.business
    facts = (f"Данные сервиса: {b['full_name']}, {b['city']}, {b['address']} ({b['district']}). "
             f"Телефон: {b['phone']}.")
    resp = await client.messages.create(
        model=cfg.review_model,
        max_tokens=cfg.review_max_tokens,
        system=SYSTEM_PROMPT + "\n\n" + facts,
        messages=[{"role": "user", "content": f"Отзыв клиента:\n<review>\n{text.strip()}\n</review>"}],
    )
    if resp.stop_reason == "refusal":
        raise RuntimeError("refusal")
    out = "".join(getattr(blk, "text", "") for blk in resp.content if getattr(blk, "type", "") == "text")
    return _parse_variants(out)


async def suggest(text: str, cfg: Config, client=None) -> Suggestion:
    text = (text or "").strip()
    if client is not None:
        try:
            return Suggestion("ai", await ai_replies(text, cfg, client))
        except Exception:  # noqa: BLE001 - любая ошибка API -> шаблоны, мастер не должен остаться без ответа
            log.exception("review AI failed, falling back to templates")
    return Suggestion("template", template_replies(text, cfg))
