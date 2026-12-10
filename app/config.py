from __future__ import annotations

import os
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


def _env(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    if value is None or value == "":
        return default
    return value


def parse_reveal_at(raw: str | None) -> datetime | None:
    """Разбирает ISO 8601 и хранит как UTC без tzinfo (наивный UTC)."""
    if not raw:
        return None
    text = raw.strip().replace("Z", "+00:00")
    parsed = datetime.fromisoformat(text)
    return to_utc_naive(parsed)


def to_utc_naive(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc).astimezone(timezone.utc).replace(tzinfo=None)
    return dt.astimezone(timezone.utc).replace(tzinfo=None)


def utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def parse_admin_telegram_ids(raw: str | None) -> tuple[int, ...]:
    if not raw:
        return ()
    out: list[int] = []
    for part in raw.split(","):
        part = part.strip()
        if part.isascii() and part.isdecimal():
            out.append(int(part))
    return tuple(out)


@dataclass(frozen=True)
class Settings:
    database_url: str
    base_url: str
    admin_token: str | None
    telegram_bot_token: str | None
    reveal_at: datetime | None
    data_dir: Path
    budget_rub: int = 1000
    admin_telegram_ids: tuple[int, ...] = ()


def get_settings() -> Settings:
    data_dir = Path(_env("DATA_DIR", "/data" if Path("/data").exists() else "data") or "data")
    data_dir.mkdir(parents=True, exist_ok=True)

    default_db = f"sqlite:///{data_dir / 'santablyat.db'}"
    return Settings(
        database_url=_env("DATABASE_URL", default_db) or default_db,
        base_url=(_env("BASE_URL", "https://santa.tedeshi.ru") or "").rstrip("/"),
        admin_token=_env("ADMIN_TOKEN"),
        telegram_bot_token=_env("TELEGRAM_BOT_TOKEN"),
        reveal_at=parse_reveal_at(_env("REVEAL_AT")),
        data_dir=data_dir,
        budget_rub=int(_env("BUDGET_RUB", "1000") or "1000"),
        admin_telegram_ids=parse_admin_telegram_ids(_env("ADMIN_TELEGRAM_IDS")),
    )


settings = get_settings()
