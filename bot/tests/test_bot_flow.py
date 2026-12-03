"""Сценарии бота через dispatcher с фейковой сессией: ни одного запроса в Telegram."""
import datetime as dt

import pytest
from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.methods import EditMessageText, SendMessage, SendPhoto, TelegramMethod
from aiogram.types import CallbackQuery, Chat, Contact, Message, Update, User

from partner_bot import ops, scheduler
from partner_bot.main import build_dispatcher

from .conftest import ADMIN, CLIENT, OTHER, at

REAL = "договорились на 19:00 — прождали час, толпа у сервиса, балаган — уехали"


class FakeSession(BaseSession):
    def __init__(self):
        super().__init__()
        self.calls: list[TelegramMethod] = []

    async def close(self):
        pass

    async def stream_content(self, *a, **kw):  # pragma: no cover
        yield b""

    async def make_request(self, bot, method, timeout=None):
        self.calls.append(method)
        if isinstance(method, (SendMessage, SendPhoto, EditMessageText)):
            return Message(message_id=len(self.calls), date=dt.datetime.now(),
                           chat=Chat(id=getattr(method, "chat_id", 0) or 0, type="private"),
                           text=getattr(method, "text", None) or getattr(method, "caption", None))
        return True

    def sent(self, chat_id):
        return [m for m in self.calls if isinstance(m, (SendMessage, EditMessageText)) and m.chat_id == chat_id]

    def texts(self, chat_id):
        return [m.text for m in self.sent(chat_id)]

    def buttons(self, chat_id):
        out = []
        for m in self.sent(chat_id):
            rm = m.reply_markup
            if rm is not None and hasattr(rm, "inline_keyboard"):
                out += [b.callback_data for row in rm.inline_keyboard for b in row]
        return out


@pytest.fixture
def env(cfg, repo):
    dp = build_dispatcher(cfg, repo)
    s = FakeSession()
    bot = Bot("123456:" + "A" * 35, session=s)
    return dp, bot, s


def _user(uid):
    return User(id=uid, is_bot=False, first_name=f"U{uid}")


def msg(uid, text=None, contact=None):
    return Update(update_id=1, message=Message(message_id=1, date=dt.datetime.now(), chat=Chat(id=uid, type="private"),
                                               from_user=_user(uid), text=text, contact=contact))


def cb(uid, data):
    m = Message(message_id=5, date=dt.datetime.now(), chat=Chat(id=uid, type="private"), text="x")
    return Update(update_id=2, callback_query=CallbackQuery(id="c", from_user=_user(uid), chat_instance="i", data=data, message=m))


async def test_booking_flow_notifies_master(env, repo):
    dp, bot, s = env
    for u in [msg(CLIENT, "/start"), cb(CLIENT, "book"), msg(CLIENT, "VW Passat 2012"), cb(CLIENT, "svc:diag"),
              cb(CLIENT, "day:20261207"), cb(CLIENT, "slot:202612071900"), cb(CLIENT, "bk:ok"),
              msg(CLIENT, contact=Contact(phone_number="+375291112233", first_name="A", user_id=CLIENT))]:
        await dp.feed_update(bot, u)
    assert any("Записали" in t and "19:00" in t for t in s.texts(CLIENT))
    assert any("Запись из бота" in t and "VW Passat" in t for t in s.texts(ADMIN))
    b = repo.day(at(19).date())[0]
    assert b.phone == "+375291112233" and b.post_id == "p1" and b.user_id == CLIENT


async def test_reminder_late_shifts_other_client(env, repo, cfg):
    dp, bot, s = env
    me, _ = ops.book(repo, "diag", at(19), user_id=CLIENT, name="A", car="VW")
    other, _ = ops.book(repo, "diag", at(20), user_id=OTHER, name="B", car="Kia")
    ops.book(repo, "chassis", at(19, 30), user_id=None, name="X", car="X")  # второй пост занят
    cfg.now = lambda: at(18, 5)
    assert await scheduler.tick(bot, cfg, repo) == 1  # клиенту на 19:00 - «через час», суточное уже не шлём
    assert f"late:{me.id}:15" in s.buttons(CLIENT) and f"rs:{me.id}" in s.buttons(CLIENT)
    await dp.feed_update(bot, cb(CLIENT, f"late:{me.id}:15"))
    assert any("19:15" in t for t in s.texts(CLIENT))
    assert any("сдвинулось на 15 мин" in t and "20:15" in t for t in s.texts(OTHER))
    assert any("опаздывает на 15 мин" in t for t in s.texts(ADMIN))
    assert await scheduler.tick(bot, cfg, repo) == 0  # повторно не шлём


async def test_reschedule_gives_next_client_early_offer(env, repo):
    dp, bot, s = env
    me, _ = ops.book(repo, "diag", at(18), user_id=CLIENT, name="A", car="VW")
    other, _ = ops.book(repo, "diag", at(19), user_id=OTHER, name="B", car="Kia")
    await dp.feed_update(bot, cb(CLIENT, f"rs:{me.id}"))
    await dp.feed_update(bot, cb(CLIENT, f"rsd:{me.id}:20261207"))
    await dp.feed_update(bot, cb(CLIENT, f"rst:{me.id}:202612072000"))
    assert any("можно приехать к <b>18:00</b>" in t.lower() or "Можно приехать к <b>18:00</b>" in t for t in s.texts(OTHER))
    await dp.feed_update(bot, cb(OTHER, f"ea:{other.id}"))
    assert repo.get(other.id).start == at(18)


async def test_status_flow_and_approval(env, repo):
    dp, bot, s = env
    me, _ = ops.book(repo, "diag", at(19), user_id=CLIENT, name="A", car="VW")
    for st in ("accepted", "diag", "approval"):
        await dp.feed_update(bot, cb(ADMIN, f"st:{me.id}:{st}"))
    assert any("Согласование работ" in t and "Итого ~165 BYN" in t for t in s.texts(CLIENT))
    assert f"ap:{me.id}:approved" in s.buttons(CLIENT)
    await dp.feed_update(bot, cb(CLIENT, f"ap:{me.id}:approved"))
    assert any("согласовал работы" in t for t in s.texts(ADMIN))
    await dp.feed_update(bot, cb(ADMIN, f"st:{me.id}:ready"))
    assert any("Готова" in t for t in s.texts(CLIENT))
    # клиент не может менять статус: admin-роутер его не пускает
    n = len(s.calls)
    await dp.feed_update(bot, cb(CLIENT, f"st:{me.id}:accepted"))
    assert repo.get(me.id).stage == "ready"
    assert not [m for m in s.calls[n:] if isinstance(m, SendMessage)]


async def test_admin_today_and_review_helper(env, repo):
    dp, bot, s = env
    ops.book(repo, "diag", at(19), user_id=CLIENT, name="A", car="VW Passat")
    await dp.feed_update(bot, msg(ADMIN, "/today"))
    board = s.texts(ADMIN)[-1]
    assert "Пост 1" in board and "19:00-20:00 VW Passat" in board
    await dp.feed_update(bot, msg(CLIENT, "/today"))
    assert not s.texts(CLIENT)
    await dp.feed_update(bot, msg(ADMIN, "/review"))
    await dp.feed_update(bot, msg(ADMIN, REAL))
    variants = [t for t in s.texts(ADMIN) if t.startswith("<b>Вариант")]
    assert len(variants) == 2 and all("шаблон" in v for v in variants)


async def test_manual_booking_by_phone(env, repo):
    dp, bot, s = env
    await dp.feed_update(bot, cb(ADMIN, "adm:new"))
    await dp.feed_update(bot, cb(ADMIN, "asvc:to"))
    await dp.feed_update(bot, cb(ADMIN, "aslot:202612071900"))
    await dp.feed_update(bot, msg(ADMIN, "Сергей, Opel Astra 2011, +375 29 000-00-00"))
    b = repo.day(at(19).date())[0]
    assert b.source == "admin" and b.car == "Opel Astra 2011" and b.user_id is None


async def test_demo_admin_toggle(env, cfg):
    dp, bot, s = env
    await dp.feed_update(bot, msg(OTHER, "/demo_admin"))
    assert cfg.is_admin(OTHER)
    await dp.feed_update(bot, msg(OTHER, "/demo_admin"))
    assert not cfg.is_admin(OTHER)


async def test_demo_flow_runs_to_ready(env, repo, monkeypatch):
    import asyncio

    from partner_bot.handlers import demo
    monkeypatch.setattr(demo, "STEP_PAUSE", 0)
    dp, bot, s = env
    await dp.feed_update(bot, msg(CLIENT, "/demo_flow"))
    texts = "\n".join(s.texts(CLIENT))
    assert "Принята" in texts and "Диагностика" in texts and "Согласование работ" in texts
    bid = repo.of_user(CLIENT, at(12))[0].id
    await dp.feed_update(bot, cb(CLIENT, f"ap:{bid}:approved"))
    for _ in range(20):
        await asyncio.sleep(0)
    texts = "\n".join(s.texts(CLIENT))
    assert "Ждём запчасти" in texts and "Готова" in texts
    assert repo.get(bid).status == "done"


async def test_body_photo_and_master_price(env, repo):
    from aiogram.types import PhotoSize
    dp, bot, s = env
    await dp.feed_update(bot, cb(CLIENT, "body"))
    await dp.feed_update(bot, msg(CLIENT, "Toyota Corolla 2010"))
    photo = Update(update_id=3, message=Message(message_id=2, date=dt.datetime.now(), chat=Chat(id=CLIENT, type="private"),
                                                from_user=_user(CLIENT), caption="вмятина на двери",
                                                photo=[PhotoSize(file_id="F1", file_unique_id="u1", width=10, height=10)]))
    await dp.feed_update(bot, photo)
    sp = [m for m in s.calls if isinstance(m, SendPhoto)]
    assert sp and sp[0].chat_id == ADMIN and "Toyota" in sp[0].caption
    await dp.feed_update(bot, cb(ADMIN, "pr:1"))
    await dp.feed_update(bot, msg(ADMIN, "≈ 250-320 BYN, 2 дня"))
    assert any("Оценка мастера" in t and "250-320" in t for t in s.texts(CLIENT))
    assert "svc:body" in s.buttons(CLIENT)
