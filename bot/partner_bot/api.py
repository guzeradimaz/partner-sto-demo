"""HTTP API для веб-виджета записи (public/widget/). Работает в одном процессе с ботом.

nginx: location /demo/partner-sto/api/ { proxy_pass http://127.0.0.1:8814/api/; }
Если API нет (статический демо-хостинг), виджет сам переключается на локальные мок-данные.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from . import ops
from . import schedule as sch
from .config import Config
from .db import Repo
from .notifier import deliver


class BookIn(BaseModel):
    service: str
    date: date
    time: str = Field(pattern=r"^\d{2}:\d{2}$")
    name: str = Field(min_length=1, max_length=60)
    phone: str = Field(min_length=5, max_length=25)
    car: str = Field(min_length=2, max_length=60)


class LateIn(BaseModel):
    minutes: int = Field(15, ge=5, le=60)


def _booking_out(cfg: Config, b: sch.Booking) -> dict:
    return {
        "id": b.id, "code": b.code, "service": b.service_id, "service_name": cfg.services[b.service_id].name,
        "start": b.start.isoformat(timespec="minutes"), "end": b.end.isoformat(timespec="minutes"),
        "post": b.post_id, "post_name": cfg.post(b.post_id).name, "status": b.status, "stage": b.stage,
        "stage_title": next((s["title"] for s in cfg.statuses if s["id"] == b.stage), None),
        "works": b.works, "approval": b.approval, "car": b.car,
    }


def create_app(cfg: Config, repo: Repo, bot=None) -> FastAPI:
    app = FastAPI(title="Partner STO booking API", docs_url=None, redoc_url=None)
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET", "POST"], allow_headers=["*"])

    @app.get("/api/health")
    def health():
        return {"ok": True, "now": cfg.now().isoformat(timespec="minutes")}

    @app.get("/api/config")
    def config():
        return cfg.raw

    @app.get("/api/days")
    def days(service: str):
        if service not in cfg.services:
            raise HTTPException(404, "unknown service")
        now = cfg.now()
        out = []
        for plus in range(cfg.booking_days):
            d = now.date() + timedelta(days=plus)
            out.append({"date": d.isoformat(), "free": len(sch.free_slots(cfg, repo.day(d), service, d, now))})
        return {"service": service, "days": out}

    @app.get("/api/slots")
    def slots(service: str, date: date):
        if service not in cfg.services:
            raise HTTPException(404, "unknown service")
        free = sch.free_slots(cfg, repo.day(date), service, date, cfg.now())
        return {"service": service, "date": date.isoformat(),
                "slots": [{"time": t.strftime("%H:%M"), "post": p} for t, p in free]}

    @app.post("/api/bookings", status_code=201)
    async def create(body: BookIn):
        if body.service not in cfg.services:
            raise HTTPException(404, "unknown service")
        start = datetime.combine(body.date, datetime.strptime(body.time, "%H:%M").time())
        if start < cfg.now() + timedelta(minutes=cfg.min_lead):
            raise HTTPException(409, "too late for this slot")
        try:
            b, notes = ops.book(repo, body.service, start, user_id=None, name=body.name.strip(),
                                car=body.car.strip(), phone=body.phone.strip(), source="web")
        except ops.SlotBusy:
            raise HTTPException(409, "slot is busy") from None
        await deliver(bot, cfg, notes)
        return _booking_out(cfg, b)

    @app.get("/api/bookings/{code}")
    def status(code: str):
        b = repo.by_code(code)
        if not b:
            raise HTTPException(404, "not found")
        return _booking_out(cfg, b)

    @app.post("/api/bookings/{code}/late")
    async def late(code: str, body: LateIn):
        b = repo.by_code(code)
        if not b or b.status != "booked":
            raise HTTPException(404, "not found")
        notes = ops.late(repo, b.id, body.minutes)
        await deliver(bot, cfg, notes)
        return {"booking": _booking_out(cfg, repo.get(b.id)),
                "changes": [{"id": c.booking_id, "from": c.old_start.strftime("%H:%M"), "to": c.new_start.strftime("%H:%M"),
                             "post": c.new_post} for c in notes[0].data["changes"]]}

    @app.post("/api/bookings/{code}/cancel")
    async def cancel(code: str):
        b = repo.by_code(code)
        if not b or b.status != "booked":
            raise HTTPException(404, "not found")
        await deliver(bot, cfg, ops.cancel(repo, b.id, cfg.now()))
        return {"ok": True}

    return app
