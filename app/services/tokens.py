from __future__ import annotations

import secrets

_ALPHABET = "abcdefghijkmnopqrstuvwxyz23456789"


def generate_token(length: int = 12) -> str:
    """Секретный токен персональной ссылки (единственный ключ доступа)."""
    return "".join(secrets.choice(_ALPHABET) for _ in range(length))
