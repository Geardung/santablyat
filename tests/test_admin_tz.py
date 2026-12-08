from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.config import parse_reveal_at, to_utc_naive


def test_parse_reveal_at_converts_to_utc_naive():
    parsed = parse_reveal_at("2026-12-20T18:00:00+03:00")
    assert parsed is not None
    assert parsed.tzinfo is None
    assert parsed == datetime(2026, 12, 20, 15, 0, 0)


def test_parse_reveal_at_z_suffix():
    parsed = parse_reveal_at("2026-12-20T18:00:00Z")
    assert parsed == datetime(2026, 12, 20, 18, 0, 0)


def test_admin_page_and_save(client: TestClient, db_session: Session):
    resp = client.get("/_admin", params={"admin_token": "test-admin-token"})
    assert resp.status_code == 200
    assert "Настройки" in resp.text

    bad = client.get("/_admin", params={"admin_token": "wrong"})
    assert bad.status_code == 403

    save = client.post(
        "/_admin",
        data={
            "admin_token": "test-admin-token",
            "reveal_at": "2026-12-20T18:00:00+03:00",
            "budget_rub": "1000",
        },
    )
    assert save.status_code == 200

    from app.models import Settings

    row = db_session.query(Settings).first()
    db_session.refresh(row)
    assert row.reveal_at == datetime(2026, 12, 20, 15, 0, 0)


def test_admin_not_shadowed_by_token_route(client: TestClient):
    """Роут /_admin не должен перехватываться /{token}."""
    resp = client.get("/_admin", params={"admin_token": "test-admin-token"})
    assert resp.status_code == 200
    assert "Ссылка не найдена" not in resp.text


def test_tma_unknown_token_404(client: TestClient):
    assert client.get("/tma/zzzzzzzz").status_code == 404
