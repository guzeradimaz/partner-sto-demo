"""Демо-записи на сегодня и завтра: вечерняя загрузка постов, чтобы /today и сдвиг очереди было на чём показать."""
from __future__ import annotations

from datetime import datetime, timedelta

from .db import Repo
from .schedule import Booking

# (день +N, пост, услуга, время, имя, авто)
DEMO = [
    (0, "p1", "chassis", "17:30", "Сергей (демо)", "Opel Astra 2011"),
    (0, "p1", "to", "20:00", "Игорь (демо)", "Renault Logan 2016"),
    (0, "p2", "diag", "18:00", "Ольга (демо)", "Kia Rio 2018"),
    (0, "p2", "chassis", "19:00", "Павел (демо)", "Skoda Octavia 2014"),
    (0, "p3", "body", "18:30", "Наталья (демо)", "Toyota Corolla 2010"),
    (0, "p3", "body", "20:00", "Виктор (демо)", "Ford Focus 2013"),
    (1, "p1", "diag", "18:00", "Денис (демо)", "Mazda 6 2009"),
    (1, "p2", "to", "19:30", "Виктор (демо)", "Ford Focus 2013"),
]


def seed(repo: Repo) -> int:
    cfg = repo.cfg
    today = cfg.now().date()
    n = 0
    for plus, pid, sid, t, name, car in DEMO:
        d = today + timedelta(days=plus)
        if cfg.post(pid).hours(d) is None:
            continue
        h, m = map(int, t.split(":"))
        repo.add(Booking(id=0, post_id=pid, service_id=sid, start=datetime(d.year, d.month, d.day, h, m),
                         duration=cfg.services[sid].duration, name=name, car=car, phone="+375 29 000-00-00",
                         source="admin"))
        n += 1
    return n


def seed_if_empty(repo: Repo) -> int:
    if repo.con.execute("SELECT COUNT(*) FROM bookings").fetchone()[0]:
        return 0
    return seed(repo)
