"""public/widget/engine.js (виджет и эмулятор) считает слоты и сдвиг очереди так же, как бот."""
import json
import shutil
import subprocess
from datetime import date, datetime

import pytest

from partner_bot import schedule as sch
from partner_bot.seed import DEMO

from .conftest import BOT

ENGINE = BOT.parent / "public" / "widget" / "engine.js"
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="node не установлен")
D = date(2026, 12, 7)  # понедельник -> weekday 0


def node(expr: str):
    js = f"const E=require({json.dumps(str(ENGINE))});const cfg=require({json.dumps(str(BOT / 'config.json'))});" \
         f"console.log(JSON.stringify({expr}))"
    return json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)


def py_bookings(cfg):
    out = []
    for i, (plus, pid, sid, t, name, car) in enumerate([d for d in DEMO if d[0] == 0], start=1):
        h, m = map(int, t.split(":"))
        out.append(sch.Booking(id=i, post_id=pid, service_id=sid, start=datetime(2026, 12, 7, h, m),
                               duration=cfg.services[sid].duration, name=name, car=car))
    return out


def test_demo_lists_match(cfg):
    js = node("E.demoBookings(cfg).map(b=>[b.post,b.svc,E.fmt(b.start),b.car])")
    py = [[b.post_id, b.service_id, b.start.strftime("%H:%M"), b.car] for b in py_bookings(cfg)]
    assert js == py


@pytest.mark.parametrize("sid", ["diag", "chassis", "to", "body"])
def test_free_slots_match(cfg, sid):
    js = node(f"E.freeSlots(cfg,E.demoBookings(cfg),'{sid}',0,600).map(s=>[E.fmt(s.t),s.post])")
    py = [[t.strftime("%H:%M"), p] for t, p in sch.free_slots(cfg, py_bookings(cfg), sid, D, datetime(2026, 12, 7, 10))]
    assert js == py


def test_late_and_early_match(cfg):
    # демо-клиент на 19:00 (диагностика, пост 1) опаздывает на 15 минут
    js = node("(()=>{const bs=E.demoBookings(cfg);bs.push({id:99,post:'p1',svc:'diag',start:1140,dur:60,status:'booked'});"
              "return E.applyLate(cfg,bs,99,15,0).map(c=>[c.id,E.fmt(c.to),c.toPost])})()")
    bs = py_bookings(cfg) + [sch.Booking(id=99, post_id="p1", service_id="diag", start=datetime(2026, 12, 7, 19), duration=60)]
    py = [[c.booking_id, c.new_start.strftime("%H:%M"), c.new_post] for c in sch.apply_late(cfg, bs, 99, 15)]
    assert js == py == [[99, "19:15", "p1"], [2, "20:15", "p1"]]
    # Ольга (пост 2) готова в 18:25 -> Павлу предлагают 18:30
    js_offer = node("(()=>{const bs=E.demoBookings(cfg);bs[2].status='done';const o=E.earlyOffer(cfg,bs,'p2',1105,0);return [o.id,E.fmt(o.to)]})()")
    bs = py_bookings(cfg)
    offer = sch.finish_early(cfg, bs, 3, datetime(2026, 12, 7, 18, 25))
    assert js_offer == [offer.booking_id, offer.new_start.strftime("%H:%M")] == [4, "18:30"]


@pytest.mark.parametrize("text", [
    "договорились на 19:00 — прождали час, толпа у сервиса, балаган — уехали",
    "очень дорого, навязали работы", "после ремонта опять стучит", "мастер нахамил", "ну такое",
    "Спасибо, быстро сделали, рекомендую!",
])
def test_review_templates_match(cfg, text):
    from partner_bot.reviews import template_replies
    assert node(f"E.reviewTemplates({json.dumps(text, ensure_ascii=False)}, cfg)") == template_replies(text, cfg)
