from __future__ import annotations

import logging

import httpx

from app.config import settings

log = logging.getLogger("notify")

_TELEGRAM_API = "https://api.telegram.org/bot{token}/sendMessage"


def notify_user(telegram_id: int | None, text: str) -> None:
    """Шлёт уведомление в Telegram, если задан токен бота и привязан аккаунт.

    Ошибки не валидный HTTP-путь — только логируем.
    """
    if not telegram_id or not settings.telegram_bot_token:
        return
    url = _TELEGRAM_API.format(token=settings.telegram_bot_token)
    try:
        resp = httpx.post(url, json={"chat_id": telegram_id, "text": text}, timeout=5.0)
        if resp.status_code >= 400:
            log.warning("telegram notify failed: %s %s", resp.status_code, resp.text[:200])
    except Exception as exc:  # noqa: BLE001
        log.warning("telegram notify error: %s", exc)
