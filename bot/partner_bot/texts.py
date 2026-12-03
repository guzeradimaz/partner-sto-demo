"""Тексты бота (HTML). Короткие: не больше 3 строк на сообщение там, где это возможно."""
from __future__ import annotations

from datetime import date, datetime
from html import escape as e

from .config import Config
from .schedule import Booking, Change

WD = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"]
MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября",
          "октября", "ноября", "декабря"]


def hm(dt: datetime) -> str:
    return dt.strftime("%H:%M")


def day_label(d: date, today: date) -> str:
    if d == today:
        return "сегодня"
    if (d - today).days == 1:
        return "завтра"
    return f"{WD[d.weekday()]}, {d.day} {MONTHS[d.month - 1]}"


def when(b: Booking, today: date) -> str:
    return f"{day_label(b.start.date(), today)} в {hm(b.start)}"


def stage_title(cfg: Config, stage: str | None) -> str:
    for s in cfg.statuses:
        if s["id"] == stage:
            return s["title"]
    return "Записан"


def welcome(cfg: Config) -> str:
    b = cfg.business
    return (f"🔧 <b>{e(b['full_name'])}</b> · {e(b['district'])}\n"
            "Запишитесь на точное время - без очереди у ворот.")


def ask_car() -> str:
    return "🚗 Марка, модель и год?\n<i>Например: Volkswagen Passat 2012</i>"


def ask_service(car: str) -> str:
    return f"<b>{e(car)}</b>\nЧто делаем?"


def service_line(cfg: Config, sid: str) -> str:
    s = cfg.services[sid]
    return f"{s.name} · ~{s.duration} мин · {s.price_text}"


def ask_day(cfg: Config, sid: str) -> str:
    return f"{e(service_line(cfg, sid))}\nВыберите день:"


def ask_slot(d: date, today: date) -> str:
    return f"Свободное время на {day_label(d, today)}.\nПост подберём сами."


def no_slots() -> str:
    return "На этот день мест нет. Выберите другой."


def confirm(cfg: Config, sid: str, car: str, start: datetime, today: date) -> str:
    return (f"<b>Проверьте запись</b>\n🚗 {e(car)} · {e(cfg.services[sid].short)}\n"
            f"🕒 {day_label(start.date(), today)} в {hm(start)}, ~{cfg.services[sid].duration} мин")


def booked(cfg: Config, b: Booking, today: date) -> str:
    return (f"✅ Записали: <b>{when(b, today)}</b>, {e(cfg.post(b.post_id).name)}.\n"
            f"Напомним за сутки и за час. Код записи: <code>{b.code}</code>")


def reminder(cfg: Config, b: Booking, offset: int, today: date) -> str:
    head = "Через час" if offset <= 60 else day_label(b.start.date(), today).capitalize()
    return (f"⏰ {head} ждём вас: <b>{hm(b.start)}</b>, {e(cfg.post(b.post_id).name)}.\n"
            f"🚗 {e(b.car)} · {e(cfg.services[b.service_id].short)}\n"
            f"📍 {e(cfg.business['address'])}")


def late_ok(b: Booking, changes: list[Change]) -> str:
    return f"👌 Ждём к <b>{hm(b.start)}</b>. Очередь пересчитали, пост за вами."


def shifted(cfg: Config, b: Booking, ch: Change) -> str:
    if ch.moved_post and ch.shifted_min == 0:
        return (f"ℹ️ Ваше время не меняется: <b>{hm(b.start)}</b>.\n"
                f"Примем на посту «{e(cfg.post(b.post_id).name)}».")
    return (f"ℹ️ Предыдущий клиент задерживается. Ваше время сдвинулось на {ch.shifted_min} мин: "
            f"<b>{hm(b.start)}</b>.\nИзвините! Если неудобно - перенесите запись.")


def early(cfg: Config, b: Booking) -> str:
    return (f"🟢 Пост освободился раньше. Можно приехать к <b>{hm(b.offer_start)}</b> "
            f"вместо {hm(b.start)}.\nУспеваете?")


def early_ok(b: Booking) -> str:
    return f"✅ Ждём к <b>{hm(b.start)}</b>."


def early_no() -> str:
    return "Хорошо, остаётся прежнее время."


def stage_msg(cfg: Config, b: Booking, stage: str) -> str:
    s = next(x for x in cfg.statuses if x["id"] == stage)
    bar = "".join("●" if i <= _idx(cfg, stage) else "○" for i in range(len(cfg.statuses)))
    msg = f"{s['emoji']} <b>{e(s['title'])}</b> · {e(b.car)}\n{e(s['text'])}\n{bar}"
    if stage == "ready":
        msg += f"\n📍 {e(cfg.business['address'])}"
    return msg


def _idx(cfg: Config, stage: str) -> int:
    return [s["id"] for s in cfg.statuses].index(stage)


def works(b: Booking) -> str:
    lines = [f"• {e(w['name'])} - {w['price']} BYN" for w in b.works]
    total = sum(int(w["price"]) for w in b.works)
    return "📝 <b>Нужно согласовать работы</b>\n" + "\n".join(lines) + f"\n<b>Итого ~{total} BYN</b> + запчасти"


def approved() -> str:
    return "👍 Согласовано. Мастер приступает."


def call_me() -> str:
    return "📞 Мастер перезвонит в ближайшее время."


def my_list_empty() -> str:
    return "Активных записей нет."


def booking_card(cfg: Config, b: Booking, today: date) -> str:
    st = stage_title(cfg, b.stage) if b.stage else "Записан"
    return (f"<b>{when(b, today)}</b> · {e(cfg.post(b.post_id).name)}\n"
            f"🚗 {e(b.car)} · {e(cfg.services[b.service_id].short)}\nСтатус: {e(st)}")


def contacts(cfg: Config) -> str:
    b = cfg.business
    return (f"📍 {e(b['city'])}, {e(b['address'])} ({e(b['district'])})\n"
            f"🕒 {e(b['hours_text'])}\n📞 {e(b['phone'])}")


def body_intro() -> str:
    return "📷 Пришлите фото повреждения.\nМастер оценит и ответит здесь."


def body_sent() -> str:
    return "✅ Фото у мастера. Ответ с примерной ценой придёт сюда."


def body_reply(text: str) -> str:
    return f"🧰 <b>Оценка мастера</b>\n{e(text)}\nТочная цена - после осмотра."


# ---------- админ ----------
def admin_new(cfg: Config, b: Booking, today: date) -> str:
    src = {"web": "с сайта", "admin": "по телефону"}.get(b.source, "из бота")
    return (f"🆕 Запись {src}: <b>{when(b, today)}</b>, {e(cfg.post(b.post_id).name)}\n"
            f"🚗 {e(b.car)} · {e(cfg.services[b.service_id].short)}\n👤 {e(b.name)} {e(b.phone)}")


def admin_late(cfg: Config, b: Booking, minutes: int, changes: list[Change]) -> str:
    out = f"⏱ {e(b.name)} опаздывает на {minutes} мин → {hm(b.start)}, {e(cfg.post(b.post_id).name)}"
    for c in changes:
        if c.moved_post and c.shifted_min == 0:
            out += f"\n↪️ запись #{c.booking_id} перенесена на {e(cfg.post(c.new_post).name)}, время прежнее"
        else:
            out += f"\n↪️ запись #{c.booking_id} сдвинута {hm(c.old_start)} → {hm(c.new_start)}"
    return out + "\nКлиентам ушли уведомления."


def admin_resched(cfg: Config, b: Booking, today: date) -> str:
    return f"🔁 {e(b.name)} перенёс запись: <b>{when(b, today)}</b>, {e(cfg.post(b.post_id).name)}"


def admin_cancel(cfg: Config, b: Booking, today: date) -> str:
    return f"❌ {e(b.name)} отменил запись {when(b, today)}"


def admin_approval(b: Booking, decision: str) -> str:
    if decision == "approved":
        return f"✅ {e(b.name)} согласовал работы по {e(b.car)}. Можно начинать."
    return f"📞 {e(b.name)} просит позвонить по работам ({e(b.car)}): {e(b.phone) or 'номер в карточке'}"


def today_board(cfg: Config, day: list[Booking], load: dict[str, int], d: date, today: date) -> str:
    out = [f"📋 <b>Посты на {day_label(d, today)}</b>"]
    for p in cfg.posts:
        items = [b for b in day if b.post_id == p.id and b.status != "cancelled"]
        out.append(f"\n<b>{e(p.name)}</b> · загрузка {load.get(p.id, 0)}%")
        if not items:
            out.append("  свободен")
        for b in items:
            mark = {"in_work": "🔧", "done": "✅"}.get(b.status, "🕒")
            st = f" · {e(stage_title(cfg, b.stage))}" if b.stage else ""
            out.append(f"  {mark} {hm(b.start)}-{hm(b.end)} {e(b.car)} ({e(cfg.services[b.service_id].short)}){st}")
    return "\n".join(out)


def admin_card(cfg: Config, b: Booking, today: date) -> str:
    st = stage_title(cfg, b.stage) if b.stage else "ещё не приехал"
    return (f"#{b.id} · <b>{when(b, today)}</b> · {e(cfg.post(b.post_id).name)}\n"
            f"🚗 {e(b.car)} · {e(cfg.services[b.service_id].name)}\n👤 {e(b.name)} {e(b.phone)}\n"
            f"Статус: {e(st)}")


def admin_photo(name: str, car: str, note: str) -> str:
    return f"📷 Оценка кузова: {e(name)}, {e(car)}\n{e(note)}".strip()


def review_ask() -> str:
    return "✍️ Вставьте текст отзыва - предложу 2 варианта ответа."


def review_variants(mode: str, variants: list[str]) -> list[str]:
    tag = "Claude" if mode == "ai" else "шаблон"
    return [f"<b>Вариант {i + 1}</b> <i>({tag})</i>\n\n{e(v)}" for i, v in enumerate(variants)]
