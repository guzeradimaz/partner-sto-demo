from datetime import date, timedelta

from partner_bot import schedule as sch
from partner_bot.schedule import Booking

from .conftest import NOW, at

D = date(2026, 12, 7)


def bk(i, post, svc, start, cfg, **kw):
    return Booking(id=i, post_id=post, service_id=svc, start=start, duration=cfg.services[svc].duration, **kw)


def times(free):
    return [t.strftime("%H:%M") for t, _ in free]


def test_slots_respect_lead_time_step_and_closing(cfg):
    free = sch.free_slots(cfg, [], "diag", D, NOW)
    t = times(free)
    assert t[0] == "13:00"  # полдень + 60 мин запаса
    assert t[-1] == "20:00"  # диагностика 60 мин должна закончиться к 21:00
    assert "13:30" in t  # шаг 30 минут


def test_duration_must_fit_before_next_booking(cfg):
    # оба поста ходовой заняты с 19:00 - 90-минутная ходовая в 18:00 уже не влезает, а в 17:30 влезает
    bs = [bk(1, "p1", "diag", at(19), cfg), bk(2, "p2", "diag", at(19), cfg)]
    t = times(sch.free_slots(cfg, bs, "chassis", D, NOW))
    assert "17:30" in t
    assert "18:00" not in t and "18:30" not in t and "19:00" not in t
    assert "20:00" not in t  # 20:00 + 90 мин > 21:00


def test_number_of_posts_limits_parallel_bookings(cfg):
    bs = [bk(1, "p1", "diag", at(19), cfg)]
    free = dict((t.strftime("%H:%M"), p) for t, p in sch.free_slots(cfg, bs, "diag", D, NOW))
    assert free["19:00"] == "p2"  # первый пост занят - даём второй
    bs.append(bk(2, "p2", "diag", at(19), cfg))
    assert "19:00" not in times(sch.free_slots(cfg, bs, "diag", D, NOW))
    # ТО умеет и кузовной пост - там 19:00 ещё свободно
    assert dict((t.strftime("%H:%M"), p) for t, p in sch.free_slots(cfg, bs, "to", D, NOW))["19:00"] == "p3"


def test_cancelled_bookings_do_not_block(cfg):
    bs = [bk(1, "p1", "diag", at(19), cfg, status="cancelled"), bk(2, "p2", "diag", at(19), cfg, status="cancelled")]
    assert "19:00" in times(sch.free_slots(cfg, bs, "diag", D, NOW))


def test_day_off_closes_post(cfg):
    sunday = D + timedelta(days=6)
    assert sch.free_slots(cfg, [], "body", sunday, NOW) == []  # кузовной пост в воскресенье не работает
    assert sch.free_slots(cfg, [], "diag", sunday, NOW)


def test_late_moves_follower_to_another_free_post(cfg):
    bs = [bk(1, "p1", "diag", at(19), cfg), bk(2, "p1", "to", at(20), cfg)]
    ch = sch.apply_late(cfg, bs, 1, 15)
    assert bs[0].start == at(19, 15)
    assert len(ch) == 2 and ch[1].booking_id == 2
    assert ch[1].moved_post and ch[1].shifted_min == 0  # время прежнее, пост другой
    assert bs[1].post_id == "p2" and bs[1].start == at(20)


def test_late_shifts_follower_when_no_post_is_free(cfg):
    bs = [
        bk(1, "p1", "diag", at(19), cfg), bk(2, "p1", "diag", at(20), cfg),
        bk(3, "p2", "chassis", at(19, 30), cfg),  # второй пост занят 19:30-21:00
    ]
    ch = sch.apply_late(cfg, bs, 1, 15)
    assert [c.booking_id for c in ch] == [1, 2]
    assert bs[1].start == at(20, 15) and bs[1].post_id == "p1"
    assert ch[1].shifted_min == 15


def test_late_cascades_along_the_chain(cfg):
    bs = [
        bk(1, "p3", "body", at(18), cfg), bk(2, "p3", "body", at(18, 30), cfg), bk(3, "p3", "body", at(19), cfg),
    ]
    ch = sch.apply_late(cfg, bs, 1, 15)
    assert [c.booking_id for c in ch] == [1, 2, 3]
    assert bs[1].start == at(18, 45) and bs[2].start == at(19, 15)


def test_late_does_not_touch_bookings_with_a_gap(cfg):
    bs = [bk(1, "p1", "diag", at(17), cfg), bk(2, "p1", "diag", at(19), cfg)]
    ch = sch.apply_late(cfg, bs, 1, 15)
    assert len(ch) == 1 and bs[1].start == at(19)


def test_reschedule_offers_early_arrival_to_next_client(cfg):
    bs = [bk(1, "p1", "diag", at(18), cfg), bk(2, "p1", "diag", at(19), cfg)]
    change, offer = sch.reschedule(cfg, bs, 1, at(20), NOW)
    assert change.new_start == at(20)
    assert offer and offer.booking_id == 2 and offer.new_start == at(18) and offer.post_id == "p1"


def test_no_early_offer_when_gap_is_small(cfg):
    bs = [bk(1, "p1", "diag", at(18), cfg), bk(2, "p1", "diag", at(19), cfg)]
    # закончили на 10 минут раньше: 18:50 -> округление до 19:00, окна нет
    assert sch.finish_early(cfg, bs, 1, at(18, 50)) is None


def test_finish_early_frees_post_for_next_client(cfg):
    bs = [bk(1, "p1", "chassis", at(17, 30), cfg), bk(2, "p1", "diag", at(19), cfg)]
    offer = sch.finish_early(cfg, bs, 1, at(18, 20))
    assert offer and offer.new_start == at(18, 30) and offer.booking_id == 2
    ch = sch.accept_early(cfg, bs, offer)
    assert bs[1].start == at(18, 30) and ch.shifted_min == -30


def test_early_offer_respects_other_bookings_in_gap(cfg):
    bs = [bk(1, "p1", "diag", at(17), cfg), bk(2, "p1", "diag", at(18), cfg), bk(3, "p1", "diag", at(19), cfg)]
    sch.cancel(cfg, bs, 3)  # отмена последнего - следующего нет
    assert sch.early_offer(cfg, bs, "p1", at(19)) is None


def test_due_reminder():
    start = at(19)
    assert sch.due_reminder(start, at(19) - timedelta(hours=25), [1440, 60], []) is None
    assert sch.due_reminder(start, at(19) - timedelta(hours=23), [1440, 60], []) == 1440
    assert sch.due_reminder(start, at(18, 10), [1440, 60], [1440]) == 60
    assert sch.due_reminder(start, at(18, 10), [1440, 60], []) == 60  # пропущенное суточное не шлём
    assert sch.due_reminder(start, at(19, 1), [1440, 60], []) is None
    assert sch.due_reminder(start, at(18, 10), [1440, 60], [60]) is None  # после часового суточное не шлём
    assert sch.passed_reminders(start, at(12), [1440, 60]) == [1440]
    assert sch.passed_reminders(start, at(18, 30), [1440, 60]) == [60, 1440]


def test_day_load(cfg):
    bs = [bk(1, "p1", "diag", at(19), cfg), bk(2, "p1", "chassis", at(10), cfg)]
    load = sch.day_load(cfg, bs, D)
    assert load["p1"] == round(100 * 150 / 720) and load["p2"] == 0
