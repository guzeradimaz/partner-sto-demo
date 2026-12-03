"""Демо-команды (только при DEMO_MODE=1): включить себе режим мастера, сбросить данные,
прогнать статус машины от «принята» до «готова», прислать напоминание прямо сейчас."""
from __future__ import annotations

import asyncio
from datetime import timedelta

from aiogram import Bot, Router
from aiogram.filters import Command, Filter
from aiogram.types import Message

from .. import keyboards as kb
from .. import ops, texts
from .. import schedule as sch
from ..config import Config
from ..db import Repo
from ..notifier import deliver
from ..seed import seed

router = Router(name="demo")

STEP_PAUSE = 2.5


class DemoOn(Filter):
    async def __call__(self, m: Message, cfg: Config) -> bool:
        return cfg.demo_mode


router.message.filter(DemoOn())

HELP = ("<b>Демо-команды</b>\n"
        "/demo_admin - режим мастера вкл/выкл\n"
        "/demo_flow - статус машины: принята → готова\n"
        "/demo_remind - напоминание о записи сейчас\n"
        "/demo_reset - сбросить записи\n"
        "/today - посты на сегодня (мастер)")


@router.message(Command("demo"))
async def demo_help(m: Message):
    await m.answer(HELP)


@router.message(Command("demo_admin"))
async def demo_admin(m: Message, cfg: Config):
    uid = m.from_user.id
    if uid in cfg.admin_ids:
        cfg.admin_ids.discard(uid)
        await m.answer("Режим мастера выключен.", reply_markup=kb.main_menu())
    else:
        cfg.admin_ids.add(uid)
        await m.answer("🛠 Вы мастер (демо). Сюда будут приходить новые записи.", reply_markup=kb.admin_menu())


@router.message(Command("demo_reset"))
async def demo_reset(m: Message, repo: Repo):
    repo.clear()
    n = seed(repo)
    await m.answer(f"Сбросил. Демо-записей: {n}.")


def _demo_booking(cfg: Config, repo: Repo, user_id: int, name: str):
    """Ближайшая запись клиента или новая на ближайшее свободное окно диагностики."""
    mine = [b for b in repo.of_user(user_id, cfg.now()) if b.status == "booked"]
    if mine:
        return mine[0]
    now = cfg.now()
    for plus in range(cfg.booking_days):
        d = now.date() + timedelta(days=plus)
        free = sch.free_slots(cfg, repo.day(d), "diag", d, now - timedelta(minutes=cfg.min_lead))
        if free:
            b, _ = ops.book(repo, "diag", free[0][0], user_id=user_id, name=name, car="VW Passat 2012 (демо)",
                            source="demo")
            return b
    return None


@router.message(Command("demo_remind"))
async def demo_remind(m: Message, cfg: Config, repo: Repo):
    b = _demo_booking(cfg, repo, m.from_user.id, m.from_user.full_name or "Клиент")
    if not b:
        return await m.answer("Нет свободных окон для демо.")
    await m.answer(texts.reminder(cfg, b, 60, cfg.now().date()), reply_markup=kb.reminder(b))


@router.message(Command("demo_flow"))
async def demo_flow(m: Message, cfg: Config, repo: Repo, bot: Bot):
    b = _demo_booking(cfg, repo, m.from_user.id, m.from_user.full_name or "Клиент")
    if not b:
        return await m.answer("Нет свободных окон для демо.")
    if b.source != "demo":
        b.source = "demo"
        repo.save(b)
    await m.answer(f"▶️ Демо: машина {b.car} приезжает на сервис…")
    for st in ("accepted", "diag", "approval"):
        await asyncio.sleep(STEP_PAUSE)
        await deliver(bot, cfg, ops.set_stage(repo, b.id, st))
    # дальше - после нажатия «Согласовать» (см. client.approval -> continue_flow)


async def continue_flow(bot: Bot, cfg: Config, repo: Repo, bid: int) -> None:
    for st in ("parts", "ready"):
        await asyncio.sleep(STEP_PAUSE)
        await deliver(bot, cfg, ops.set_stage(repo, bid, st))
