"""Отправка уведомлений из ops.Notice: клиенту в его чат, мастерам - всем ADMIN_IDS."""
from __future__ import annotations

import logging

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

from . import keyboards as kb
from . import texts
from .config import Config
from .ops import Notice

log = logging.getLogger(__name__)


async def safe_send(bot: Bot, chat_id: int, text: str, markup=None) -> bool:
    try:
        await bot.send_message(chat_id, text, reply_markup=markup)
        return True
    except TelegramAPIError as exc:  # клиент заблокировал бота и т.п.
        log.warning("send to %s failed: %s", chat_id, exc)
        return False


def render(cfg: Config, n: Notice) -> tuple[str, object | None]:
    b, today = n.booking, cfg.now().date()
    if n.kind == "shifted":
        return texts.shifted(cfg, b, n.data["change"]), kb.shifted(b)
    if n.kind == "early":
        return texts.early(cfg, b), kb.early(b)
    if n.kind == "stage":
        st = n.data["stage"]
        if st == "approval":
            return texts.stage_msg(cfg, b, st) + "\n\n" + texts.works(b), kb.approval(b)
        return texts.stage_msg(cfg, b, st), None
    if n.kind == "new_admin":
        return texts.admin_new(cfg, b, today), None
    if n.kind == "late_admin":
        return texts.admin_late(cfg, b, n.data["minutes"], n.data["changes"]), None
    if n.kind == "resched_admin":
        return texts.admin_resched(cfg, b, today), None
    if n.kind == "cancel_admin":
        return texts.admin_cancel(cfg, b, today), None
    if n.kind == "approval_admin":
        return texts.admin_approval(b, n.data["decision"]), None
    raise ValueError(n.kind)


async def deliver(bot: Bot | None, cfg: Config, notices: list[Notice], skip_user: int | None = None) -> int:
    """Рассылает уведомления. skip_user - кому не слать (он уже видит ответ в своём чате)."""
    if bot is None:
        return 0
    sent = 0
    for n in notices:
        text, markup = render(cfg, n)
        targets = list(cfg.admin_ids) if n.to_admins else ([n.user_id] if n.user_id else [])
        for chat in targets:
            if chat == skip_user and not n.to_admins:
                continue
            sent += await safe_send(bot, chat, text, markup)
    return sent
