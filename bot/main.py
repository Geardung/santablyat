from __future__ import annotations

import asyncio
import logging
import os

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import Message

from app.config import settings
from app.database import SessionLocal
from app.models import Message as DbMessage
from app.models import Pair, User
from app.services.state import assign_pairs_if_needed, ensure_settings

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("bot")

dp = Dispatcher()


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


@dp.message(CommandStart(deep_link=True))
async def start_deep(message: Message, command: CommandStart):
    token = command.args or ""
    user = _link_user(message.from_user.id, token)  # type: ignore[union-attr]
    if user is None:
        await message.answer("Ссылка не найдена или этот Telegram уже занят.")
        return
    await message.answer(
        f"Аккаунт привязан к профилю «{user.name}». "
        f"Личная страница: {settings.base_url}/{user.token}"
    )


@dp.message(CommandStart())
async def start(message: Message):
    await message.answer(
        "Это бот Тайного Санты. Откройте персональную ссылку с сайта "
        "и нажмите «Открыть в Telegram», либо перешлите сюда ссылку вида "
        f"{settings.base_url}/ваш-токен — команда /start ваш-токен"
    )


@dp.message(Command("help"))
async def help_cmd(message: Message):
    await message.answer(
        "Бот присылает уведомления, когда появятся данные получателя "
        "и когда придёт анонимное сообщение. Управлять анкетой можно на сайте."
    )


@dp.message(F.text)
async def fallback(message: Message):
    await message.answer("Используйте /start ваш-токен для привязки.")


async def notify(token: str, text: str) -> None:
    bot_token = settings.telegram_bot_token
    if not bot_token:
        return
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.token == token).first()
        if user is None or not user.telegram_id:
            return
        bot = Bot(token=bot_token)
        try:
            await bot.send_message(user.telegram_id, text)
        finally:
            await bot.session.close()
    finally:
        db.close()


async def main() -> None:
    token = os.environ.get("TELEGRAM_BOT_TOKEN") or settings.telegram_bot_token
    if not token:
        log.warning("TELEGRAM_BOT_TOKEN is empty; bot disabled")
        return

    db = SessionLocal()
    try:
        ensure_settings(db)
        assign_pairs_if_needed(db)
    finally:
        db.close()

    bot = Bot(token=token)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
