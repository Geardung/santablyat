"""Telegram-бот Тайного Санты.

Привязка анкеты, приём /start без анкеты, уведомления с сайта.
"""
from __future__ import annotations

import asyncio
import logging
import os

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import Message

from app.config import settings
from app.database import SessionLocal
from app.models import User
from app.services.notify import notify_admins

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("bot")

dp = Dispatcher()

WAIT_FOR_LINK_TEXT = (
    "Администратор САШКА уже получил ваш ID, "
    "жди пока Санёчек привяжет анкету к твоему телеграмму."
)


def _link_user(telegram_id: int, token: str) -> User | None:
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.token == token).first()
        if user is None:
            return None
        existing = db.query(User).filter(User.telegram_id == telegram_id).first()
        if existing is not None and existing.id != user.id:
            return None
        user.telegram_id = telegram_id
        db.commit()
        db.refresh(user)
        return user
    finally:
        db.close()


def _find_by_telegram(telegram_id: int) -> User | None:
    db = SessionLocal()
    try:
        return db.query(User).filter(User.telegram_id == telegram_id).first()
    finally:
        db.close()


def _admin_start_alert(from_user) -> str:
    tg_id = from_user.id
    username = f"@{from_user.username}" if from_user.username else "—"
    name = from_user.full_name or "—"
    return (
        "Новый /start в боте, анкеты ещё нет.\n"
        f"Telegram ID: {tg_id}\n"
        f"Username: {username}\n"
        f"Имя: {name}"
    )


@dp.message(CommandStart(deep_link=True))
async def start_deep(message: Message, command: CommandStart):
    token = command.args or ""
    user = _link_user(message.from_user.id, token)  # type: ignore[union-attr]
    if user is None:
        await message.answer("Ссылка не найдена или этот Telegram уже занят.")
        return
    await message.answer(
        f"Аккаунт привязан к профилю «{user.name}».\n"
        f"Личная страница: {settings.base_url}/{user.token}"
    )


@dp.message(CommandStart())
async def start(message: Message):
    from_user = message.from_user
    if from_user is None:
        await message.answer(WAIT_FOR_LINK_TEXT)
        return

    user = _find_by_telegram(from_user.id)
    if user is None:
        notify_admins(_admin_start_alert(from_user))
        await message.answer(WAIT_FOR_LINK_TEXT)
        return

    await message.answer(
        f"Ты в игре, «{user.name}».\n"
        f"Личная страница: {settings.base_url}/{user.token}"
    )


@dp.message(Command("help"))
async def help_cmd(message: Message):
    await message.answer(
        "Привязка анкеты и уведомления с сайта.\n"
        "Если анкеты ещё нет — просто /start, Сашка разберётся."
    )


@dp.message(F.text)
async def fallback(message: Message):
    from_user = message.from_user
    if from_user is not None and _find_by_telegram(from_user.id) is None:
        await message.answer(WAIT_FOR_LINK_TEXT)
        return
    await message.answer("Используйте /start ваш-токен для привязки.")


async def main() -> None:
    token = os.environ.get("TELEGRAM_BOT_TOKEN") or settings.telegram_bot_token
    if not token:
        log.warning("TELEGRAM_BOT_TOKEN is empty; bot disabled")
        return

    bot = Bot(token=token)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
