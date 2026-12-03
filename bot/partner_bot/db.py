"""SQLite-хранилище записей и заявок по фото. Синхронный sqlite3: нагрузка у СТО крошечная."""
from __future__ import annotations

import json
import random
import sqlite3
import string
from dataclasses import fields
from datetime import date, datetime, timedelta
from pathlib import Path

from .config import Config
from .schedule import Booking

SCHEMA = """
CREATE TABLE IF NOT EXISTS bookings (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  post_id TEXT NOT NULL,
  service_id TEXT NOT NULL,
  start TEXT NOT NULL,
  duration INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'booked',
  user_id INTEGER,
  name TEXT DEFAULT '',
  car TEXT DEFAULT '',
  phone TEXT DEFAULT '',
  stage TEXT,
  source TEXT DEFAULT 'tg',
  reminders_sent TEXT DEFAULT '[]',
  works TEXT DEFAULT '[]',
  approval TEXT,
  offer_start TEXT,
  offer_post TEXT,
  code TEXT DEFAULT '',
  created TEXT
);
CREATE INDEX IF NOT EXISTS ix_b_start ON bookings(start);
CREATE TABLE IF NOT EXISTS photo_requests (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  name TEXT DEFAULT '',
  car TEXT DEFAULT '',
  file_id TEXT,
  note TEXT DEFAULT '',
  reply TEXT,
  status TEXT DEFAULT 'new',
  created TEXT
);
"""

_DT = ("start", "offer_start")
_JSON = ("reminders_sent", "works")


def _row_to_booking(r: sqlite3.Row) -> Booking:
    d = dict(r)
    d.pop("created", None)
    for k in _DT:
        d[k] = datetime.fromisoformat(d[k]) if d[k] else None
    for k in _JSON:
        d[k] = json.loads(d[k] or "[]")
    return Booking(**d)


def _code() -> str:
    return "".join(random.choices(string.ascii_uppercase.replace("O", "").replace("I", "") + "23456789", k=5))


class Repo:
    def __init__(self, cfg: Config, path: str | None = None):
        self.cfg = cfg
        path = path or cfg.db_path
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.con = sqlite3.connect(path, check_same_thread=False)
        self.con.row_factory = sqlite3.Row
        self.con.executescript(SCHEMA)

    # ---------- bookings ----------
    def add(self, b: Booking) -> Booking:
        b.code = b.code or _code()
        cols = [f.name for f in fields(Booking) if f.name != "id"]
        vals = [self._val(c, getattr(b, c)) for c in cols]
        cur = self.con.execute(
            f"INSERT INTO bookings ({','.join(cols)}, created) VALUES ({','.join('?' * len(cols))}, ?)",
            vals + [self.cfg.now().isoformat()],
        )
        self.con.commit()
        b.id = cur.lastrowid
        return b

    @staticmethod
    def _val(col, v):
        if col in _DT:
            return v.isoformat() if v else None
        if col in _JSON:
            return json.dumps(v, ensure_ascii=False)
        return v

    def save(self, *bs: Booking) -> None:
        cols = [f.name for f in fields(Booking) if f.name != "id"]
        for b in bs:
            self.con.execute(
                f"UPDATE bookings SET {','.join(c + '=?' for c in cols)} WHERE id=?",
                [self._val(c, getattr(b, c)) for c in cols] + [b.id],
            )
        self.con.commit()

    def get(self, bid: int) -> Booking | None:
        r = self.con.execute("SELECT * FROM bookings WHERE id=?", (bid,)).fetchone()
        return _row_to_booking(r) if r else None

    def by_code(self, code: str) -> Booking | None:
        r = self.con.execute("SELECT * FROM bookings WHERE code=?", (code.strip().upper(),)).fetchone()
        return _row_to_booking(r) if r else None

    def day(self, d: date) -> list[Booking]:
        a = datetime.combine(d, datetime.min.time())
        rows = self.con.execute(
            "SELECT * FROM bookings WHERE start>=? AND start<? ORDER BY start",
            (a.isoformat(), (a + timedelta(days=1)).isoformat()),
        ).fetchall()
        return [_row_to_booking(r) for r in rows]

    def upcoming(self, now: datetime) -> list[Booking]:
        rows = self.con.execute(
            "SELECT * FROM bookings WHERE status='booked' AND start>? ORDER BY start", (now.isoformat(),)
        ).fetchall()
        return [_row_to_booking(r) for r in rows]

    def of_user(self, user_id: int, now: datetime) -> list[Booking]:
        rows = self.con.execute(
            "SELECT * FROM bookings WHERE user_id=? AND status IN ('booked','in_work') AND start>=? ORDER BY start",
            (user_id, (now - timedelta(hours=12)).isoformat()),
        ).fetchall()
        return [_row_to_booking(r) for r in rows]

    def in_work(self) -> list[Booking]:
        rows = self.con.execute("SELECT * FROM bookings WHERE status='in_work' ORDER BY start").fetchall()
        return [_row_to_booking(r) for r in rows]

    def mark_reminder(self, b: Booking, offset: int) -> None:
        b.reminders_sent = sorted(set(b.reminders_sent) | {offset})
        self.save(b)

    def clear(self) -> None:
        self.con.execute("DELETE FROM bookings")
        self.con.execute("DELETE FROM photo_requests")
        self.con.commit()

    # ---------- photo requests (кузовной) ----------
    def add_photo(self, user_id: int, name: str, car: str, file_id: str | None, note: str) -> int:
        cur = self.con.execute(
            "INSERT INTO photo_requests (user_id,name,car,file_id,note,created) VALUES (?,?,?,?,?,?)",
            (user_id, name, car, file_id, note, self.cfg.now().isoformat()),
        )
        self.con.commit()
        return cur.lastrowid

    def photo(self, rid: int) -> dict | None:
        r = self.con.execute("SELECT * FROM photo_requests WHERE id=?", (rid,)).fetchone()
        return dict(r) if r else None

    def reply_photo(self, rid: int, text: str) -> None:
        self.con.execute("UPDATE photo_requests SET reply=?, status='answered' WHERE id=?", (text, rid))
        self.con.commit()
