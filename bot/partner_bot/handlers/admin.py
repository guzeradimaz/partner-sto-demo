"""Мастер: посты на день (/today), карточка машины со сменой статуса, запись по телефону,
ответ ценой на фото кузова, помощник ответов на отзывы."""
from __future__ import annotations

from datetime import timedelta

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from .. import keyboards as kb
from .. import ops, texts
from .. import schedule as sch
from ..config import Config
from ..db import Repo
from ..notifier import deliver, safe_send
from ..reviews import suggest
from ..states import AdminFlow
from .common import IsAdmin, edit_or_send, parse_dt

router = Router(name="admin")
router.message.filter(IsAdmin())
router.callback_query.filter(IsAdmin())


@router.message(Command("admin"))
async def admin(m: Message, state: FSMContext):
    await state.set_state(None)
    await m.answer("🛠 <b>Панель мастера</b>", reply_markup=kb.admin_menu())


@router.callback_query(F.data == "adm:menu")
async def admin_cb(cb: CallbackQuery, state: FSMContext):
    await state.set_state(None)
    await edit_or_send(cb, "🛠 <b>Панель мастера</b>", kb.admin_menu())
    await cb.answer()


def _board(cfg: Config, repo: Repo, plus_days: int = 0):
    today = cfg.now().date()
    d = today + timedelta(days=plus_days)
    day = repo.day(d)
    return texts.today_board(cfg, day, sch.day_load(cfg, day, d), d, today), kb.admin_day(day, today)


@router.message(Command("today"))
async def today_cmd(m: Message, cfg: Config, repo: Repo):
    text, markup = _board(cfg, repo)
    await m.answer(text, reply_markup=markup)


@router.callback_query(F.data.in_({"adm:today", "adm:tomorrow"}))
async def today_cb(cb: CallbackQuery, cfg: Config, repo: Repo):
    text, markup = _board(cfg, repo, 1 if cb.data == "adm:tomorrow" else 0)
    await edit_or_send(cb, text, markup)
    await cb.answer()


@router.callback_query(F.data == "adm:work")
async def in_work(cb: CallbackQuery, cfg: Config, repo: Repo):
    bs = repo.in_work()
    await edit_or_send(cb, "🔧 Машины в работе:" if bs else "Сейчас машин в работе нет.", kb.admin_day(bs, cfg.now().date()))
    await cb.answer()


@router.callback_query(F.data.startswith("adm:b:"))
async def card(cb: CallbackQuery, cfg: Config, repo: Repo):
    b = repo.get(int(cb.data.split(":")[2]))
    if not b:
        return await cb.answer("Нет записи")
    await edit_or_send(cb, texts.admin_card(cfg, b, cfg.now().date()), kb.admin_card(cfg, b))
    await cb.answer()


@router.callback_query(F.data.startswith("st:"))
async def set_stage(cb: CallbackQuery, cfg: Config, repo: Repo, bot: Bot):
    _, bid, stage = cb.data.split(":")
    notes = ops.set_stage(repo, int(bid), stage, now=cfg.now())
    b = repo.get(int(bid))
    tail = "\n<i>Клиенту ушло уведомление.</i>" if b.user_id else "\n<i>Клиент без Telegram - позвоните ему.</i>"
    await edit_or_send(cb, texts.admin_card(cfg, b, cfg.now().date()) + tail, kb.admin_card(cfg, b))
    await deliver(bot, cfg, notes)
    early = [n for n in notes if n.kind == "early"]
    if early:
        await cb.message.answer(f"🟢 Пост свободен раньше - предложили {early[0].booking.name} приехать к "
                                f"{texts.hm(early[0].booking.offer_start)}.")
    await cb.answer()


@router.callback_query(F.data.startswith("alate:"))
async def admin_late(cb: CallbackQuery, cfg: Config, repo: Repo, bot: Bot):
    _, bid, mins = cb.data.split(":")
    notes = ops.late(repo, int(bid), int(mins))
    await deliver(bot, cfg, notes[1:])
    await cb.message.answer(texts.admin_late(cfg, notes[0].booking, int(mins), notes[0].data["changes"]))
    await cb.answer()


# ---------- запись по телефону ----------
@router.callback_query(F.data == "adm:new")
async def manual(cb: CallbackQuery, cfg: Config):
    await edit_or_send(cb, "➕ Что делаем?", kb.admin_services(cfg))
    await cb.answer()


@router.callback_query(F.data.startswith("asvc:"))
async def manual_svc(cb: CallbackQuery, cfg: Config, repo: Repo, state: FSMContext):
    sid = cb.data.split(":")[1]
    now = cfg.now()
    times = []
    for plus in range(cfg.booking_days):
        d = now.date() + timedelta(days=plus)
        times = [t for t, _ in sch.free_slots(cfg, repo.day(d), sid, d, now)]
        if times:
            break
    if not times:
        return await cb.answer("Свободных окон нет", show_alert=True)
    await state.update_data(asvc=sid)
    await edit_or_send(cb, f"Ближайшее свободное ({texts.day_label(times[0].date(), now.date())}):",
                       kb.slots(times, prefix="aslot", back="adm:new"))
    await cb.answer()


@router.callback_query(F.data.startswith("aslot:"))
async def manual_slot(cb: CallbackQuery, state: FSMContext):
    await state.update_data(astart=parse_dt(cb.data.split(":")[1]).isoformat())
    await state.set_state(AdminFlow.manual_client)
    await edit_or_send(cb, "Имя, авто и телефон одной строкой:\n<i>Сергей, Opel Astra 2011, +375 29 000-00-00</i>")
    await cb.answer()


@router.message(AdminFlow.manual_client, F.text)
async def manual_done(m: Message, cfg: Config, repo: Repo, state: FSMContext):
    from datetime import datetime
    data = await state.get_data()
    parts = [p.strip() for p in m.text.split(",")]
    name, car, phone = (parts + ["", "", ""])[:3]
    try:
        b, _ = ops.book(repo, data["asvc"], datetime.fromisoformat(data["astart"]), user_id=None,
                        name=name or "Клиент", car=car or "-", phone=phone, source="admin")
    except ops.SlotBusy:
        await state.set_state(None)
        return await m.answer("Это окно уже заняли.", reply_markup=kb.admin_menu())
    await state.set_state(None)
    await m.answer(texts.admin_new(cfg, b, cfg.now().date()), reply_markup=kb.admin_menu())


# ---------- оценка кузова ----------
@router.callback_query(F.data.startswith("pr:"))
async def photo_price(cb: CallbackQuery, state: FSMContext):
    await state.update_data(prid=int(cb.data.split(":")[1]))
    await state.set_state(AdminFlow.photo_price)
    await cb.message.answer("💬 Примерная цена и срок для клиента:\n<i>≈ 250-320 BYN, 2 дня</i>")
    await cb.answer()


@router.message(AdminFlow.photo_price, F.text)
async def photo_price_done(m: Message, repo: Repo, state: FSMContext, bot: Bot):
    rid = (await state.get_data()).get("prid")
    req = repo.photo(rid) if rid else None
    await state.set_state(None)
    if not req:
        return await m.answer("Заявка не найдена.")
    repo.reply_photo(rid, m.text.strip())
    ok = await safe_send(bot, req["user_id"], texts.body_reply(m.text.strip()), kb.body_reply_kb())
    await m.answer("✅ Ответ отправлен клиенту." if ok else "Не удалось отправить, клиент закрыл бота.",
                   reply_markup=kb.admin_menu())


# ---------- отзывы ----------
@router.message(Command("review"))
async def review_cmd(m: Message, state: FSMContext):
    await state.set_state(AdminFlow.review)
    await m.answer(texts.review_ask())


@router.callback_query(F.data == "adm:review")
async def review_cb(cb: CallbackQuery, state: FSMContext):
    await state.set_state(AdminFlow.review)
    await cb.message.answer(texts.review_ask())
    await cb.answer()


@router.message(AdminFlow.review, F.text)
async def review_text(m: Message, cfg: Config, state: FSMContext, ai_client=None):
    await state.set_state(None)
    await m.bot.send_chat_action(m.chat.id, "typing")
    s = await suggest(m.text, cfg, ai_client)
    for v in texts.review_variants(s.mode, s.variants):
        await m.answer(v)
    await m.answer("Скопируйте вариант и вставьте в ответ на отзыв в Google Картах.", reply_markup=kb.admin_menu())
