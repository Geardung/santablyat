from __future__ import annotations

import logging

import httpx

from app.config import settings

log = logging.getLogger("notify")

_TELEGRAM_API = "https://api.telegram.org/bot{token}/sendMessage"

REVEAL_TEXT = "ВОТ пары расскрыты, зайди и посмотри чё ты ждёшь..."
BUTTON_OPEN = "Открыть"


def _personal_url(token: str) -> str:
    return f"{settings.base_url}/{token}"


def notify_user(
    telegram_id: int | None,
    text: str,
    button_text: str | None = None,
    button_url: str | None = None,
) -> None:
    """Шлёт уведомление в Telegram, если задан токен бота и привязан аккаунт.

    Ошибки не валидный HTTP-путь — только логируем.
    """
    if not telegram_id or not settings.telegram_bot_token:
        return
    url = _TELEGRAM_API.format(token=settings.telegram_bot_token)
    payload: dict = {"chat_id": telegram_id, "text": text}
    if button_text and button_url:
        payload["reply_markup"] = {
            "inline_keyboard": [[{"text": button_text, "url": button_url}]]
        }
    try:
        resp = httpx.post(url, json=payload, timeout=5.0)
        if resp.status_code >= 400:
            log.warning("telegram notify failed: %s %s", resp.status_code, resp.text[:200])
    except Exception as exc:  # noqa: BLE001
        log.warning("telegram notify error: %s", exc)


def notify_admins(text: str) -> None:
    for admin_id in settings.admin_telegram_ids:
        notify_user(admin_id, text)


def notify_new_message(telegram_id: int | None, body: str, token: str) -> None:
    text = f"Вам пришло новое анонимное сообщение:\n\n«{body}»"
    notify_user(telegram_id, text, BUTTON_OPEN, _personal_url(token))


def notify_profile_linked(telegram_id: int | None, name: str, token: str) -> None:
    text = f"Анкета «{name}» привязана к твоему Telegram."
    notify_user(telegram_id, text, BUTTON_OPEN, _personal_url(token))


def broadcast_reveal(db) -> int:
    """Рассылка о вскрытии пар всем, кто привязал Telegram."""
    return broadcast_to_all(db, REVEAL_TEXT)


def broadcast_to_all(db, text: str, button_text: str = BUTTON_OPEN) -> int:
    """Своя рассылка в Telegram всем участникам с привязкой. Возвращает число отправок."""
    from app.models import User

    users = db.query(User).filter(User.telegram_id.isnot(None)).all()
    sent = 0
    for user in users:
        notify_user(user.telegram_id, text, button_text, _personal_url(user.token))
        sent += 1
    return sent
