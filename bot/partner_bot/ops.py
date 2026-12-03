"""Операции над записями: БД + движок расписания. Возвращают список уведомлений (Notice),
которые потом рендерит texts.py и отправляет notifier.py. Используется и ботом, и API."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from . import schedule as sch
from .db import Repo
from .schedule import Booking


class SlotBusy(Exception):
    pass


@dataclass
class Notice:
    kind: str  # shifted | early | stage | late_admin | new_admin | approval_admin | resched_admin
    booking: Booking
    to_admins: bool = False
    data: dict = field(default_factory=dict)

    @property
    def user_id(self) -> int | None:
        return None if self.to_admins else self.booking.user_id


def book(repo: Repo, service_id: str, start: datetime, *, user_id: int | None, name: str, car: str,
         phone: str = "", source: str = "tg") -> tuple[Booking, list[Notice]]:
    cfg = repo.cfg
    if service_id not in cfg.services:
        raise ValueError("unknown service")
    day = repo.day(start.date())
    pid = sch.pick_post(cfg, day, service_id, start)
    if not pid:
        raise SlotBusy()
    b = repo.add(Booking(id=0, post_id=pid, service_id=service_id, start=start,
                         duration=cfg.services[service_id].duration, user_id=user_id, name=name,
                         car=car, phone=phone, source=source,
                         reminders_sent=sch.passed_reminders(start, cfg.now(), cfg.reminders)))
    return b, [Notice("new_admin", b, to_admins=True)]


def _persist_changes(repo: Repo, day: list[Booking], changes: list[sch.Change]) -> list[Booking]:
    ids = {c.booking_id for c in changes}
    changed = [b for b in day if b.id in ids]
    repo.save(*changed)
    return changed


def late(repo: Repo, bid: int, minutes: int) -> list[Notice]:
    b = repo.get(bid)
    day = repo.day(b.start.date())
    changes = sch.apply_late(repo.cfg, day, bid, minutes)
    _persist_changes(repo, day, changes)
    by_id = {x.id: x for x in day}
    me = by_id[bid]
    notes = [Notice("late_admin", me, to_admins=True, data={"minutes": minutes, "changes": changes[1:]})]
    for c in changes[1:]:
        notes.append(Notice("shifted", by_id[c.booking_id], data={"change": c}))
    return notes


def _offer_notice(repo: Repo, day: list[Booking], offer: sch.EarlyOffer | None) -> list[Notice]:
    if not offer:
        return []
    nb = next(x for x in day if x.id == offer.booking_id)
    nb.offer_start, nb.offer_post = offer.new_start, offer.post_id
    repo.save(nb)
    return [Notice("early", nb, data={"offer": offer})]


def reschedule(repo: Repo, bid: int, new_start: datetime, now: datetime | None = None) -> tuple[Booking, list[Notice]]:
    b = repo.get(bid)
    old_day = repo.day(b.start.date())
    if new_start.date() != b.start.date():
        # переносим на другой день: освобождаем старое окно, бронируем новое
        target = repo.day(new_start.date())
        pid = sch.pick_post(repo.cfg, target, b.service_id, new_start)
        if not pid:
            raise SlotBusy()
        old_start, old_post = b.start, b.post_id
        me = next(x for x in old_day if x.id == bid)
        me.status = "cancelled"  # временно, чтобы окно считалось свободным
        offer = sch.early_offer(repo.cfg, old_day, old_post, old_start, now)
        me.status = "booked"
        me.start, me.post_id = new_start, pid
        me.reminders_sent = sch.passed_reminders(new_start, now or repo.cfg.now(), repo.cfg.reminders)
        repo.save(me)
        notes = _offer_notice(repo, old_day, offer)
    else:
        try:
            change, offer = sch.reschedule(repo.cfg, old_day, bid, new_start, now)
        except ValueError:
            raise SlotBusy() from None
        me = next(x for x in old_day if x.id == bid)
        me.reminders_sent = sch.passed_reminders(new_start, now or repo.cfg.now(), repo.cfg.reminders)
        repo.save(me)
        notes = _offer_notice(repo, old_day, offer)
    return me, [Notice("resched_admin", me, to_admins=True)] + notes


def cancel(repo: Repo, bid: int, now: datetime | None = None) -> list[Notice]:
    b = repo.get(bid)
    day = repo.day(b.start.date())
    offer = sch.cancel(repo.cfg, day, bid, now)
    repo.save(next(x for x in day if x.id == bid))
    return [Notice("cancel_admin", b, to_admins=True)] + _offer_notice(repo, day, offer)


def accept_early(repo: Repo, bid: int) -> Booking:
    b = repo.get(bid)
    if not b or not b.offer_start:
        raise SlotBusy()
    day = repo.day(b.start.date())
    offer = sch.EarlyOffer(bid, b.start, b.offer_start, b.offer_post)
    try:
        sch.accept_early(repo.cfg, day, offer)
    except ValueError:
        raise SlotBusy() from None
    me = next(x for x in day if x.id == bid)
    me.offer_start = me.offer_post = None
    me.reminders_sent = sch.passed_reminders(me.start, repo.cfg.now(), repo.cfg.reminders)
    repo.save(me)
    return me


def decline_early(repo: Repo, bid: int) -> None:
    b = repo.get(bid)
    b.offer_start = b.offer_post = None
    repo.save(b)


# ---------- статус машины ----------
def stage_ids(repo: Repo) -> list[str]:
    return [s["id"] for s in repo.cfg.statuses]


def set_stage(repo: Repo, bid: int, stage: str, works: list[dict] | None = None,
              now: datetime | None = None) -> list[Notice]:
    if stage not in stage_ids(repo):
        raise ValueError("unknown stage")
    b = repo.get(bid)
    b.stage = stage
    notes: list[Notice] = []
    if stage == "approval":
        b.works = works if works is not None else (b.works or list(repo.cfg.raw.get("demo_works", [])))
        b.approval = "pending"
    if stage == "ready":
        b.status = "done"
        repo.save(b)
        now = now or repo.cfg.now()
        day = repo.day(b.start.date())
        if now < b.end:  # закончили раньше плана - пост свободен, зовём следующего
            notes += _offer_notice(repo, day, sch.early_offer(repo.cfg, day, b.post_id, now, now))
    else:
        if b.status == "booked":
            b.status = "in_work"
        repo.save(b)
    return [Notice("stage", b, data={"stage": stage})] + notes


def next_stage(repo: Repo, stage: str | None) -> str:
    ids = stage_ids(repo)
    if stage is None:
        return ids[0]
    i = ids.index(stage)
    return ids[min(i + 1, len(ids) - 1)]


def decide_works(repo: Repo, bid: int, decision: str) -> list[Notice]:
    if decision not in ("approved", "call"):
        raise ValueError("bad decision")
    b = repo.get(bid)
    b.approval = decision
    repo.save(b)
    return [Notice("approval_admin", b, to_admins=True, data={"decision": decision})]


def works_total(b: Booking) -> int:
    return sum(int(w.get("price", 0)) for w in b.works)
