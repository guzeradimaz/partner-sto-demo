"""Клиент: запись на пост, мои записи, напоминания (Еду / Опаздываю / Перенести),
«можно приехать раньше», согласование работ, оценка кузова по фото."""
from __future__ import annotations

import asyncio

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from .. import keyboards as kb
from .. import ops, texts
from .. import schedule as sch
from ..config import Config
from ..db import Repo
from ..notifier import deliver, safe_send
from ..states import BodyFlow, BookFlow
from .common import edit_or_send, parse_d, parse_dt

router = Router(name="client")


def _mine(cfg: Config, b, user_id: int) -> bool:
    return b is not None and (b.user_id == user_id or cfg.is_admin(user_id))


@router.message(CommandStart())
@router.message(Command("menu"))
async def start(m: Message, cfg: Config, state: FSMContext):
    await state.clear()
    await m.answer(texts.welcome(cfg), reply_markup=kb.main_menu())


@router.callback_query(F.data == "menu")
async def menu(cb: CallbackQuery, cfg: Config, state: FSMContext):
    await state.set_state(None)
    await edit_or_send(cb, texts.welcome(cfg), kb.main_menu())
    await cb.answer()


@router.callback_query(F.data == "noop")
async def noop(cb: CallbackQuery):
    await cb.answer("👌")


@router.callback_query(F.data == "contacts")
async def contacts(cb: CallbackQuery, cfg: Config):
    await edit_or_send(cb, texts.contacts(cfg), kb.back_menu())
    await cb.answer()


# ---------- запись ----------
@router.message(Command("book"))
async def book_cmd(m: Message, state: FSMContext):
    await state.set_state(BookFlow.car)
    await m.answer(texts.ask_car())


@router.callback_query(F.data == "book")
async def book(cb: CallbackQuery, cfg: Config, state: FSMContext):
    data = await state.get_data()
    if data.get("car"):
        await edit_or_send(cb, texts.ask_service(data["car"]), kb.services(cfg))
    else:
        await state.set_state(BookFlow.car)
        await edit_or_send(cb, texts.ask_car())
    await cb.answer()


@router.message(BookFlow.car, F.text)
async def got_car(m: Message, cfg: Config, state: FSMContext):
    car = m.text.strip()[:60]
    await state.update_data(car=car)
    await state.set_state(None)
    data = await state.get_data()
    if data.get("svc"):
        await m.answer(texts.ask_day(cfg, data["svc"]), reply_markup=kb.days(cfg, cfg.now().date()))
    else:
        await m.answer(texts.ask_service(car), reply_markup=kb.services(cfg))


@router.callback_query(F.data.startswith("svc:"))
async def pick_service(cb: CallbackQuery, cfg: Config, state: FSMContext):
    sid = cb.data.split(":")[1]
    if sid not in cfg.services:
        return await cb.answer("Нет такой услуги")
    await state.update_data(svc=sid)
    if not (await state.get_data()).get("car"):
        await state.set_state(BookFlow.car)
        await edit_or_send(cb, texts.ask_car())
    else:
        await edit_or_send(cb, texts.ask_day(cfg, sid), kb.days(cfg, cfg.now().date()))
    await cb.answer()


@router.callback_query(F.data == "book_days")
async def back_days(cb: CallbackQuery, cfg: Config, state: FSMContext):
    sid = (await state.get_data()).get("svc")
    if not sid:
        return await book(cb, cfg, state)
    await edit_or_send(cb, texts.ask_day(cfg, sid), kb.days(cfg, cfg.now().date()))
    await cb.answer()


@router.callback_query(F.data.startswith("day:"))
async def pick_day(cb: CallbackQuery, cfg: Config, repo: Repo, state: FSMContext):
    sid = (await state.get_data()).get("svc")
    if not sid:
        return await book(cb, cfg, state)
    d = parse_d(cb.data.split(":")[1])
    times = [t for t, _ in sch.free_slots(cfg, repo.day(d), sid, d, cfg.now())]
    if not times:
        await cb.answer(texts.no_slots(), show_alert=True)
        return
    await edit_or_send(cb, texts.ask_slot(d, cfg.now().date()), kb.slots(times))
    await cb.answer()


@router.callback_query(F.data.startswith("slot:"))
async def pick_slot(cb: CallbackQuery, cfg: Config, state: FSMContext):
    data = await state.get_data()
    if not data.get("svc") or not data.get("car"):
        return await book(cb, cfg, state)
    start = parse_dt(cb.data.split(":")[1])
    await state.update_data(start=start.isoformat())
    await edit_or_send(cb, texts.confirm(cfg, data["svc"], data["car"], start, cfg.now().date()), kb.confirm())
    await cb.answer()


@router.callback_query(F.data == "bk:ok")
async def confirm(cb: CallbackQuery, cfg: Config, repo: Repo, state: FSMContext, bot: Bot):
    data = await state.get_data()
    if not data.get("phone"):
        await state.set_state(BookFlow.phone)
        await cb.message.answer("📞 Номер для связи? Мастер позвонит, только если что-то изменится.",
                                reply_markup=kb.phone_request())
        return await cb.answer()
    await _do_book(cb.message, cb.from_user, cfg, repo, state, bot)
    await cb.answer()


@router.message(BookFlow.phone)
async def got_phone(m: Message, cfg: Config, repo: Repo, state: FSMContext, bot: Bot):
    phone = m.contact.phone_number if m.contact else ("" if (m.text or "") == "Пропустить" else (m.text or "")[:20])
    await state.update_data(phone=phone or "-")
    await state.set_state(None)
    await _do_book(m, m.from_user, cfg, repo, state, bot)


async def _do_book(msg: Message, user, cfg: Config, repo: Repo, state: FSMContext, bot: Bot):
    from datetime import datetime
    data = await state.get_data()
    try:
        b, notes = ops.book(repo, data["svc"], datetime.fromisoformat(data["start"]), user_id=user.id,
                            name=user.full_name or "Клиент", car=data["car"],
                            phone="" if data.get("phone") == "-" else data.get("phone", ""))
    except ops.SlotBusy:
        await msg.answer("Это время только что заняли 😕 Выберите другое.", reply_markup=kb.REMOVE)
        await msg.answer(texts.ask_day(cfg, data["svc"]), reply_markup=kb.days(cfg, cfg.now().date()))
        return
    await state.update_data(svc=None, start=None)
    await msg.answer(texts.booked(cfg, b, cfg.now().date()), reply_markup=kb.REMOVE)
    await msg.answer("Что дальше?", reply_markup=kb.main_menu())
    await deliver(bot, cfg, notes)


# ---------- мои записи ----------
@router.message(Command("my"))
async def my_cmd(m: Message, cfg: Config, repo: Repo):
    bs = repo.of_user(m.from_user.id, cfg.now())
    await m.answer("Ваши записи:" if bs else texts.my_list_empty(), reply_markup=kb.my_list(bs, cfg.now().date()))


@router.callback_query(F.data == "my")
async def my(cb: CallbackQuery, cfg: Config, repo: Repo):
    bs = repo.of_user(cb.from_user.id, cfg.now())
    await edit_or_send(cb, "Ваши записи:" if bs else texts.my_list_empty(), kb.my_list(bs, cfg.now().date()))
    await cb.answer()


@router.callback_query(F.data.startswith("mb:"))
async def my_booking(cb: CallbackQuery, cfg: Config, repo: Repo):
    b = repo.get(int(cb.data.split(":")[1]))
    if not _mine(cfg, b, cb.from_user.id):
        return await cb.answer("Запись не найдена")
    await edit_or_send(cb, texts.booking_card(cfg, b, cfg.now().date()), kb.my_card(b))
    await cb.answer()


@router.callback_query(F.data.startswith("cx:"))
async def cancel(cb: CallbackQuery, cfg: Config, repo: Repo, bot: Bot):
    bid = int(cb.data.split(":")[1])
    b = repo.get(bid)
    if not _mine(cfg, b, cb.from_user.id) or b.status != "booked":
        return await cb.answer("Нельзя отменить")
    notes = ops.cancel(repo, bid, cfg.now())
    await edit_or_send(cb, "❌ Запись отменена.", kb.back_menu())
    await deliver(bot, cfg, notes)
    await cb.answer()


# ---------- напоминание: Еду / Опаздываю / Перенести ----------
@router.callback_query(F.data.startswith("go:"))
async def going(cb: CallbackQuery, cfg: Config, repo: Repo):
    b = repo.get(int(cb.data.split(":")[1]))
    if not _mine(cfg, b, cb.from_user.id):
        return await cb.answer()
    await cb.message.edit_reply_markup(reply_markup=None)
    await cb.message.answer(f"👍 Ждём к {texts.hm(b.start)}. Пост свободен.")
    await cb.answer()


@router.callback_query(F.data.startswith("late:"))
async def late(cb: CallbackQuery, cfg: Config, repo: Repo, bot: Bot):
    _, bid, mins = cb.data.split(":")
    b = repo.get(int(bid))
    if not _mine(cfg, b, cb.from_user.id) or b.status != "booked":
        return await cb.answer("Запись уже не активна")
    notes = ops.late(repo, b.id, int(mins))
    me = repo.get(b.id)
    await cb.message.edit_reply_markup(reply_markup=None)
    await cb.message.answer(texts.late_ok(me, notes[0].data["changes"]))
    await deliver(bot, cfg, notes)
    await cb.answer()


@router.callback_query(F.data.startswith("rs:"))
async def resched_start(cb: CallbackQuery, cfg: Config, repo: Repo):
    b = repo.get(int(cb.data.split(":")[1]))
    if not _mine(cfg, b, cb.from_user.id) or b.status != "booked":
        return await cb.answer("Запись уже не активна")
    await cb.message.answer("🔁 На какой день перенести?", reply_markup=kb.days(cfg, cfg.now().date(), prefix=f"rsd:{b.id}"))
    await cb.answer()


@router.callback_query(F.data.startswith("rsd:"))
async def resched_day(cb: CallbackQuery, cfg: Config, repo: Repo):
    _, bid, ds = cb.data.split(":")
    b = repo.get(int(bid))
    if not _mine(cfg, b, cb.from_user.id):
        return await cb.answer()
    d = parse_d(ds)
    day = [x for x in repo.day(d) if x.id != b.id]
    times = [t for t, _ in sch.free_slots(cfg, day, b.service_id, d, cfg.now()) if t != b.start]
    if not times:
        return await cb.answer(texts.no_slots(), show_alert=True)
    await edit_or_send(cb, texts.ask_slot(d, cfg.now().date()), kb.slots(times, prefix=f"rst:{b.id}", back=f"rs:{b.id}"))
    await cb.answer()


@router.callback_query(F.data.startswith("rst:"))
async def resched_slot(cb: CallbackQuery, cfg: Config, repo: Repo, bot: Bot):
    _, bid, ts = cb.data.split(":")
    b = repo.get(int(bid))
    if not _mine(cfg, b, cb.from_user.id):
        return await cb.answer()
    try:
        me, notes = ops.reschedule(repo, b.id, parse_dt(ts), cfg.now())
    except ops.SlotBusy:
        return await cb.answer("Это время уже заняли", show_alert=True)
    await edit_or_send(cb, "✅ Перенесли: <b>" + texts.when(me, cfg.now().date()) + "</b>.", kb.back_menu())
    await deliver(bot, cfg, notes)
    await cb.answer()


# ---------- «можно приехать раньше» ----------
@router.callback_query(F.data.startswith("ea:"))
async def early_yes(cb: CallbackQuery, cfg: Config, repo: Repo, bot: Bot):
    b = repo.get(int(cb.data.split(":")[1]))
    if not _mine(cfg, b, cb.from_user.id):
        return await cb.answer()
    try:
        me = ops.accept_early(repo, b.id)
    except ops.SlotBusy:
        await edit_or_send(cb, "Окно уже заняли, остаётся прежнее время.")
        return await cb.answer()
    await edit_or_send(cb, texts.early_ok(me))
    await deliver(bot, cfg, [ops.Notice("resched_admin", me, to_admins=True)])
    await cb.answer()


@router.callback_query(F.data.startswith("en:"))
async def early_no(cb: CallbackQuery, cfg: Config, repo: Repo):
    b = repo.get(int(cb.data.split(":")[1]))
    if _mine(cfg, b, cb.from_user.id):
        ops.decline_early(repo, b.id)
    await edit_or_send(cb, texts.early_no())
    await cb.answer()


# ---------- согласование работ ----------
@router.callback_query(F.data.startswith("ap:"))
async def approval(cb: CallbackQuery, cfg: Config, repo: Repo, bot: Bot):
    _, bid, decision = cb.data.split(":")
    b = repo.get(int(bid))
    if not _mine(cfg, b, cb.from_user.id) or b.approval != "pending":
        return await cb.answer("Уже отвечено")
    notes = ops.decide_works(repo, b.id, decision)
    await cb.message.edit_reply_markup(reply_markup=None)
    await cb.message.answer(texts.approved() if decision == "approved" else texts.call_me())
    await deliver(bot, cfg, notes)
    await cb.answer()
    if decision == "approved" and cfg.demo_mode and b.source == "demo":
        from .demo import continue_flow
        asyncio.create_task(continue_flow(bot, cfg, repo, b.id))


# ---------- кузов по фото ----------
@router.callback_query(F.data == "body")
async def body(cb: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    if data.get("car"):
        await state.set_state(BodyFlow.photo)
        await edit_or_send(cb, texts.body_intro())
    else:
        await state.set_state(BodyFlow.car)
        await edit_or_send(cb, texts.ask_car())
    await cb.answer()


@router.message(BodyFlow.car, F.text)
async def body_car(m: Message, state: FSMContext):
    await state.update_data(car=m.text.strip()[:60])
    await state.set_state(BodyFlow.photo)
    await m.answer(texts.body_intro())


@router.message(BodyFlow.photo, F.photo)
async def body_photo(m: Message, cfg: Config, repo: Repo, state: FSMContext, bot: Bot):
    car = (await state.get_data()).get("car", "")
    file_id = m.photo[-1].file_id
    rid = repo.add_photo(m.from_user.id, m.from_user.full_name or "", car, file_id, m.caption or "")
    await state.set_state(None)
    await m.answer(texts.body_sent(), reply_markup=kb.main_menu())
    for admin in cfg.admin_ids:
        try:
            await bot.send_photo(admin, file_id, caption=texts.admin_photo(m.from_user.full_name or "", car, m.caption or ""),
                                 reply_markup=kb.admin_photo(rid))
        except Exception:  # noqa: BLE001
            await safe_send(bot, admin, texts.admin_photo(m.from_user.full_name or "", car, m.caption or ""), kb.admin_photo(rid))


@router.message(BodyFlow.photo)
async def body_need_photo(m: Message):
    await m.answer("Нужна именно фотография 📷")
