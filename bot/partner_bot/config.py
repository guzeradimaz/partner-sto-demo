"""Загрузка config.json (данные СТО) и переменных окружения (.env)."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

BOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = BOT_DIR / "config.json"


def _load_dotenv() -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:  # pragma: no cover
        return
    load_dotenv(BOT_DIR / ".env")


def hm(s: str) -> time:
    h, m = s.split(":")
    return time(int(h), int(m))


@dataclass
class Service:
    id: str
    name: str
    short: str
    duration: int
    price_from: int | None
    price_to: int | None
    photo: bool = False

    @property
    def price_text(self) -> str:
        if self.price_from is None:
            return "цена по фото"
        return f"{self.price_from}-{self.price_to} BYN"


@dataclass
class Post:
    id: str
    name: str
    services: list[str]
    open: time
    close: time
    days_off: list[int] = field(default_factory=list)  # 0 = пн

    def hours(self, day: date) -> tuple[datetime, datetime] | None:
        if day.weekday() in self.days_off:
            return None
        return datetime.combine(day, self.open), datetime.combine(day, self.close)


@dataclass
class Config:
    raw: dict
    services: dict[str, Service]
    posts: list[Post]
    tz: ZoneInfo
    token: str = ""
    admin_ids: set[int] = field(default_factory=set)
    demo_mode: bool = True
    db_path: str = str(BOT_DIR / "data" / "partner.db")
    http_host: str = "127.0.0.1"
    http_port: int = 8814
    anthropic_key: str = ""
    site_url: str = "https://guzerchuk.site/demo/partner-sto/site/"

    # --- удобные поля из config.json ---
    @property
    def business(self) -> dict:
        return self.raw["business"]

    @property
    def step(self) -> int:
        return int(self.raw["slot_step_min"])

    @property
    def min_lead(self) -> int:
        return int(self.raw["min_lead_min"])

    @property
    def early_notice(self) -> int:
        return int(self.raw["early_notice_min"])

    @property
    def reminders(self) -> list[int]:
        return [int(x) for x in self.raw["reminders_min"]]

    @property
    def statuses(self) -> list[dict]:
        return self.raw["statuses"]

    @property
    def booking_days(self) -> int:
        return int(self.raw["booking_days"])

    @property
    def review_model(self) -> str:
        return os.getenv("REVIEW_MODEL") or self.raw.get("review_ai", {}).get("model", "claude-sonnet-5")

    @property
    def review_max_tokens(self) -> int:
        return int(self.raw.get("review_ai", {}).get("max_tokens", 1500))

    def now(self) -> datetime:
        """Текущее местное время без tzinfo (все даты в БД - местные)."""
        return datetime.now(self.tz).replace(tzinfo=None, second=0, microsecond=0)

    def post(self, post_id: str) -> Post:
        return next(p for p in self.posts if p.id == post_id)

    def is_admin(self, user_id: int) -> bool:
        return user_id in self.admin_ids


def parse_config(raw: dict, **env) -> Config:
    services = {
        s["id"]: Service(
            id=s["id"], name=s["name"], short=s.get("short", s["name"]), duration=int(s["duration"]),
            price_from=s.get("price_from"), price_to=s.get("price_to"), photo=bool(s.get("photo")),
        )
        for s in raw["services"]
    }
    posts = [
        Post(id=p["id"], name=p["name"], services=list(p["services"]), open=hm(p["open"]),
             close=hm(p["close"]), days_off=list(p.get("days_off", [])))
        for p in raw["posts"]
    ]
    return Config(raw=raw, services=services, posts=posts, tz=ZoneInfo(raw.get("timezone", "Europe/Minsk")), **env)


def load_config(path: str | Path | None = None) -> Config:
    _load_dotenv()
    path = Path(path or os.getenv("CONFIG_PATH") or DEFAULT_CONFIG)
    raw = json.loads(path.read_text(encoding="utf-8"))
    admins = {int(x) for x in os.getenv("ADMIN_IDS", "").replace(" ", "").split(",") if x}
    env = dict(
        token=os.getenv("BOT_TOKEN", ""),
        admin_ids=admins,
        demo_mode=os.getenv("DEMO_MODE", "1") == "1",
        anthropic_key=os.getenv("ANTHROPIC_API_KEY", ""),
        http_host=os.getenv("HTTP_HOST", "127.0.0.1"),
        http_port=int(os.getenv("HTTP_PORT", "8814")),
    )
    if os.getenv("DB_PATH"):
        env["db_path"] = os.environ["DB_PATH"]
    return parse_config(raw, **env)
