"""Инлайн-клавиатуры. callback_data короткие: префикс:аргументы."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from aiogram.types import (InlineKeyboardButton as B, InlineKeyboardMarkup as M, KeyboardButton,
                           ReplyKeyboardMarkup, ReplyKeyboardRemove)

from .config import Config
from .schedule import Booking
from .texts import WD, day_label, hm


def _rows(btns: list[B], n: int) -> list[list[B]]:
    return [btns[i:i + n] for i in range(0, len(btns), n)]


def main_menu() -> M:
    return M(inline_keyboard=[
        [B(text="🗓 Записаться", callback_data="book")],
        [B(text="📋 Мои записи", callback_data="my"), B(text="📷 Кузов по фото", callback_data="body")],
        [B(text="📍 Адрес и контакты", callback_data="contacts")],
    ])


def back_menu() -> M:
    return M(inline_keyboard=[[B(text="‹ Меню", callback_data="menu")]])


def services(cfg: Config) -> M:
    btns = [B(text=s.short + (" 📷" if s.photo else ""), callback_data=f"svc:{s.id}") for s in cfg.services.values()]
    return M(inline_keyboard=_rows(btns, 2) + [[B(text="‹ Меню", callback_data="menu")]])


def days(cfg: Config, today: date, prefix: str = "day") -> M:
    btns = []
    for i in range(cfg.booking_days):
        d = today + timedelta(days=i)
        label = day_label(d, today) if i < 2 else f"{WD[d.weekday()]} {d.day:02d}.{d.month:02d}"
        btns.append(B(text=label, callback_data=f"{prefix}:{d:%Y%m%d}"))
    return M(inline_keyboard=_rows(btns, 3) + [[B(text="‹ Меню", callback_data="menu")]])


def slots(times: list[datetime], prefix: str = "slot", back: str = "book_days") -> M:
    btns = [B(text=hm(t), callback_data=f"{prefix}:{t:%Y%m%d%H%M}") for t in times[:24]]
    return M(inline_keyboard=_rows(btns, 4) + [[B(text="‹ Другой день", callback_data=back)]])


def confirm() -> M:
    return M(inline_keyboard=[[B(text="✅ Записаться", callback_data="bk:ok")],
                              [B(text="‹ Другое время", callback_data="book_days")]])


def phone_request() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="📞 Отправить номер", request_contact=True)],
                                         [KeyboardButton(text="Пропустить")]],
                               resize_keyboard=True, one_time_keyboard=True)


REMOVE = ReplyKeyboardRemove()


def reminder(b: Booking, late_min: int = 15) -> M:
    return M(inline_keyboard=[
        [B(text="🚗 Еду", callback_data=f"go:{b.id}")],
        [B(text=f"⏱ Опаздываю на {late_min} мин", callback_data=f"late:{b.id}:{late_min}")],
        [B(text="🔁 Перенести", callback_data=f"rs:{b.id}")],
    ])


def early(b: Booking) -> M:
    return M(inline_keyboard=[[B(text=f"✅ Приеду к {hm(b.offer_start)}", callback_data=f"ea:{b.id}"),
                               B(text="Оставить как есть", callback_data=f"en:{b.id}")]])


def shifted(b: Booking) -> M:
    return M(inline_keyboard=[[B(text="👌 Ок", callback_data="noop"), B(text="🔁 Перенести", callback_data=f"rs:{b.id}")]])


def approval(b: Booking) -> M:
    return M(inline_keyboard=[[B(text="✅ Согласовать", callback_data=f"ap:{b.id}:approved"),
                               B(text="📞 Позвонить мне", callback_data=f"ap:{b.id}:call")]])


def my_list(bs: list[Booking], today: date) -> M:
    rows = [[B(text=f"{day_label(b.start.date(), today)} {hm(b.start)} · {b.car[:18]}", callback_data=f"mb:{b.id}")] for b in bs]
    return M(inline_keyboard=rows + [[B(text="‹ Меню", callback_data="menu")]])


def my_card(b: Booking) -> M:
    rows = []
    if b.status == "booked":
        rows.append([B(text="⏱ Опаздываю", callback_data=f"late:{b.id}:15"), B(text="🔁 Перенести", callback_data=f"rs:{b.id}")])
        rows.append([B(text="❌ Отменить", callback_data=f"cx:{b.id}")])
    rows.append([B(text="‹ Мои записи", callback_data="my")])
    return M(inline_keyboard=rows)


def body_reply_kb() -> M:
    return M(inline_keyboard=[[B(text="🗓 Записаться на осмотр", callback_data="svc:body")], [B(text="‹ Меню", callback_data="menu")]])


# ---------- админ ----------
def admin_menu() -> M:
    return M(inline_keyboard=[
        [B(text="📋 Посты сегодня", callback_data="adm:today"), B(text="Завтра", callback_data="adm:tomorrow")],
        [B(text="🔧 В работе", callback_data="adm:work"), B(text="➕ Записать по телефону", callback_data="adm:new")],
        [B(text="✍️ Ответ на отзыв", callback_data="adm:review")],
    ])


def admin_day(bs: list[Booking], today: date) -> M:
    rows = [[B(text=f"{hm(b.start)} · {b.car[:20]}", callback_data=f"adm:b:{b.id}")] for b in bs if b.status != "cancelled"]
    return M(inline_keyboard=rows[:20] + [[B(text="‹ Панель", callback_data="adm:menu")]])


def admin_card(cfg: Config, b: Booking) -> M:
    ids = [s["id"] for s in cfg.statuses]
    cur = ids.index(b.stage) if b.stage in ids else -1
    nxt = [s for s in cfg.statuses[cur + 1:]]
    btns = [B(text=("✅ " if s["id"] == "ready" else "→ ") + s["title"], callback_data=f"st:{b.id}:{s['id']}") for s in nxt]
    rows = _rows(btns, 2)
    if b.status == "booked":
        rows.append([B(text="⏱ Клиент опаздывает 15 мин", callback_data=f"alate:{b.id}:15")])
    rows.append([B(text="‹ Посты", callback_data="adm:today")])
    return M(inline_keyboard=rows)


def admin_photo(rid: int) -> M:
    return M(inline_keyboard=[[B(text="💬 Ответить ценой", callback_data=f"pr:{rid}")]])


def admin_services(cfg: Config) -> M:
    btns = [B(text=s.short, callback_data=f"asvc:{s.id}") for s in cfg.services.values()]
    return M(inline_keyboard=_rows(btns, 2) + [[B(text="‹ Панель", callback_data="adm:menu")]])
