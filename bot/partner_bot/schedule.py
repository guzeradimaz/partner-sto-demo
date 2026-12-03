"""Расписание постов: свободные слоты с учётом длительности работ и числа постов,
сдвиг очереди при опоздании/переносе и предложение «можно приехать раньше».

Чистые функции над списком Booking, без БД и Telegram - их легко тестировать.
Все даты - местное время без tzinfo.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from .config import Config

ACTIVE = ("booked", "in_work")  # занимают пост


@dataclass
class Booking:
    id: int
    post_id: str
    service_id: str
    start: datetime
    duration: int
    status: str = "booked"  # booked | in_work | done | cancelled
    user_id: int | None = None
    name: str = ""
    car: str = ""
    phone: str = ""
    stage: str | None = None
    source: str = "tg"
    reminders_sent: list[int] = field(default_factory=list)
    works: list[dict] = field(default_factory=list)  # [{name, price}] на согласовании
    approval: str | None = None  # pending | approved | call
    offer_start: datetime | None = None  # действующее предложение «приехать раньше»
    offer_post: str | None = None
    code: str = ""  # короткий код записи для сайта

    @property
    def end(self) -> datetime:
        return self.start + timedelta(minutes=self.duration)

    @property
    def active(self) -> bool:
        return self.status in ACTIVE


@dataclass
class Change:
    """Что поменялось у записи после пересчёта очереди - для уведомления клиента."""
    booking_id: int
    old_start: datetime
    new_start: datetime
    old_post: str
    new_post: str

    @property
    def shifted_min(self) -> int:
        return int((self.new_start - self.old_start).total_seconds() // 60)

    @property
    def moved_post(self) -> bool:
        return self.old_post != self.new_post


@dataclass
class EarlyOffer:
    booking_id: int
    old_start: datetime
    new_start: datetime
    post_id: str


def _overlap(a0: datetime, a1: datetime, b0: datetime, b1: datetime) -> bool:
    return a0 < b1 and b0 < a1


def post_is_free(cfg: Config, bookings: list[Booking], post_id: str, start: datetime, minutes: int,
                 ignore: int | None = None) -> bool:
    post = cfg.post(post_id)
    hours = post.hours(start.date())
    end = start + timedelta(minutes=minutes)
    if not hours or start < hours[0] or end > hours[1]:
        return False
    for b in bookings:
        if b.id == ignore or b.post_id != post_id or not b.active:
            continue
        if _overlap(start, end, b.start, b.end):
            return False
    return True


def posts_for(cfg: Config, service_id: str) -> list[str]:
    return [p.id for p in cfg.posts if service_id in p.services]


def pick_post(cfg: Config, bookings: list[Booking], service_id: str, start: datetime,
              ignore: int | None = None) -> str | None:
    dur = cfg.services[service_id].duration
    for pid in posts_for(cfg, service_id):
        if post_is_free(cfg, bookings, pid, start, dur, ignore):
            return pid
    return None


def free_slots(cfg: Config, bookings: list[Booking], service_id: str, day: date,
               now: datetime | None = None) -> list[tuple[datetime, str]]:
    """Время начала, когда хотя бы один подходящий пост свободен на всю длительность работы."""
    now = now or cfg.now()
    earliest = now + timedelta(minutes=cfg.min_lead)
    opens = [h for h in (cfg.post(pid).hours(day) for pid in posts_for(cfg, service_id)) if h]
    if not opens:
        return []
    t = min(h[0] for h in opens)
    last = max(h[1] for h in opens)
    out: list[tuple[datetime, str]] = []
    step = timedelta(minutes=cfg.step)
    while t < last:
        if t >= earliest:
            pid = pick_post(cfg, bookings, service_id, t)
            if pid:
                out.append((t, pid))
        t += step
    return out


def day_load(cfg: Config, bookings: list[Booking], day: date) -> dict[str, int]:
    """Загрузка постов за день, % от рабочего времени."""
    out = {}
    for p in cfg.posts:
        h = p.hours(day)
        if not h:
            out[p.id] = 0
            continue
        total = (h[1] - h[0]).total_seconds() / 60
        busy = sum(b.duration for b in bookings if b.post_id == p.id and b.active and b.start.date() == day)
        out[p.id] = round(100 * busy / total) if total else 0
    return out


def _cascade(cfg: Config, bookings: list[Booking], moved: Booking, changes: list[Change], since: datetime) -> None:
    """После сдвига записи `moved` расталкиваем следующие записи на её посту.

    Каждую задетую запись сначала пробуем оставить на её времени, но на другом свободном посту;
    если такого нет - сдвигаем на конец предыдущей. Продолжаем по цепочке.
    """
    prev = moved
    followers = sorted(
        (b for b in bookings if b.id != moved.id and b.post_id == moved.post_id and b.active
         and b.status == "booked" and b.start >= since),
        key=lambda b: b.start,
    )
    for b in followers:
        if b.start >= prev.end:
            break
        old_start, old_post = b.start, b.post_id
        alt = next((pid for pid in posts_for(cfg, b.service_id)
                    if pid != b.post_id and post_is_free(cfg, bookings, pid, b.start, b.duration, ignore=b.id)), None)
        if alt:
            b.post_id = alt
            changes.append(Change(b.id, old_start, b.start, old_post, alt))
            continue  # prev не меняется: пост освобождён от b
        b.start = prev.end
        changes.append(Change(b.id, old_start, b.start, old_post, b.post_id))
        prev = b


def apply_late(cfg: Config, bookings: list[Booking], booking_id: int, minutes: int) -> list[Change]:
    """Клиент опаздывает: его запись сдвигается, очередь на посту пересчитывается.

    Первый элемент списка - сама запись опоздавшего.
    """
    b = next(x for x in bookings if x.id == booking_id)
    old = b.start
    b.start = b.start + timedelta(minutes=minutes)
    changes = [Change(b.id, old, b.start, b.post_id, b.post_id)]
    _cascade(cfg, bookings, b, changes, since=old)
    return changes


def _gap_start(bookings: list[Booking], post_id: str, before: datetime, floor: datetime) -> datetime:
    """Когда пост реально свободен перед моментом `before` (конец предыдущей записи, не раньше floor)."""
    ends = [b.end for b in bookings if b.post_id == post_id and b.active and b.end <= before]
    return max([floor] + [e for e in ends if e > floor]) if ends else floor


def early_offer(cfg: Config, bookings: list[Booking], post_id: str, free_from: datetime,
                now: datetime | None = None) -> EarlyOffer | None:
    """Пост свободен с `free_from`: если следующий клиент на этом посту записан заметно позже
    (на early_notice_min и больше), предлагаем ему приехать раньше. Клиент сам решает, успеет ли."""
    now = now or cfg.now()
    free_from = max(free_from, now)
    # округляем вверх до шага
    step = cfg.step
    mins = free_from.hour * 60 + free_from.minute
    r = (-mins) % step
    free_from = free_from + timedelta(minutes=r)
    nxt = sorted(
        (b for b in bookings if b.post_id == post_id and b.status == "booked" and b.start >= free_from
         and b.start.date() == free_from.date()),
        key=lambda b: b.start,
    )
    if not nxt:
        return None
    b = nxt[0]
    gap_from = _gap_start(bookings, post_id, b.start, free_from)
    if (b.start - gap_from) < timedelta(minutes=cfg.early_notice):
        return None
    if not post_is_free(cfg, bookings, post_id, gap_from, b.duration, ignore=b.id):
        return None
    return EarlyOffer(b.id, b.start, gap_from, post_id)


def reschedule(cfg: Config, bookings: list[Booking], booking_id: int, new_start: datetime,
               now: datetime | None = None) -> tuple[Change, EarlyOffer | None]:
    """Перенос записи на новое время. Освободившееся окно предлагается следующему клиенту."""
    b = next(x for x in bookings if x.id == booking_id)
    pid = pick_post(cfg, bookings, b.service_id, new_start, ignore=b.id)
    if not pid:
        raise ValueError("slot is busy")
    old_start, old_post = b.start, b.post_id
    b.start, b.post_id = new_start, pid
    offer = early_offer(cfg, bookings, old_post, old_start, now)
    return Change(b.id, old_start, new_start, old_post, pid), offer


def cancel(cfg: Config, bookings: list[Booking], booking_id: int, now: datetime | None = None) -> EarlyOffer | None:
    b = next(x for x in bookings if x.id == booking_id)
    b.status = "cancelled"
    return early_offer(cfg, bookings, b.post_id, b.start, now)


def finish_early(cfg: Config, bookings: list[Booking], booking_id: int, at: datetime) -> EarlyOffer | None:
    """Мастер закончил раньше плана: пост свободен с `at`."""
    b = next(x for x in bookings if x.id == booking_id)
    b.status = "done"
    return early_offer(cfg, bookings, b.post_id, at, now=at)


def accept_early(cfg: Config, bookings: list[Booking], offer: EarlyOffer) -> Change:
    b = next(x for x in bookings if x.id == offer.booking_id)
    if not post_is_free(cfg, bookings, offer.post_id, offer.new_start, b.duration, ignore=b.id):
        raise ValueError("slot is busy")
    ch = Change(b.id, b.start, offer.new_start, b.post_id, offer.post_id)
    b.start, b.post_id = offer.new_start, offer.post_id
    return ch


def due_reminder(start: datetime, now: datetime, offsets: list[int], sent: list[int]) -> int | None:
    """Какое напоминание пора отправить (минуты до начала) или None. Шлём только самое близкое."""
    left = (start - now).total_seconds() / 60
    if left <= 0:
        return None
    # более раннее (суточное) не шлём, если уже ушло более близкое (часовое)
    due = [o for o in offsets if left <= o and o not in sent and all(x > o for x in sent)]
    return min(due) if due else None


def passed_reminders(start: datetime, now: datetime, offsets: list[int]) -> list[int]:
    """Напоминания, окно которых уже наступило в момент записи/переноса: их не шлём, клиент и так в курсе."""
    left = (start - now).total_seconds() / 60
    return sorted(o for o in offsets if left <= o)
