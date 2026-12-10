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
    assert "Пульт" in resp.text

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


def test_admin_reveal_now(client: TestClient, db_session: Session):
    resp = client.post(
        "/_admin/reveal-now",
        data={"admin_token": "test-admin-token"},
        follow_redirects=False,
    )
    assert resp.status_code == 303

    from app.models import Settings

    row = db_session.query(Settings).first()
    db_session.refresh(row)
    assert row.reveal_at is not None
    assert to_utc_naive(row.reveal_at) <= datetime.utcnow() + timedelta(seconds=5)


def test_admin_create_user_returns_link(client: TestClient, db_session: Session):
    resp = client.post(
        "/_admin/users",
        data={
            "admin_token": "test-admin-token",
            "name": "Гость из Анапы",
            "about": "Любит серфинг, кофе и тёплые носки зимой.",
            "wishes": "Без сладкого",
            "telegram_id": "777000111",
        },
    )
    assert resp.status_code == 200
    assert "ссылка нового участника" in resp.text.lower()

    from app.models import User

    user = db_session.query(User).filter(User.name == "Гость из Анапы").first()
    assert user is not None
    assert user.token in resp.text
    assert user.telegram_id == 777000111


def test_admin_hides_pairing(client: TestClient, db_session: Session):
    client.post(
        "/register",
        data={
            "name": "Анна",
            "about": "Любит кофе, настолки и длинные прогулки зимой.",
            "wishes": "",
            "budget_confirmed": "1",
        },
    )
    client.post(
        "/register",
        data={
            "name": "Борис",
            "about": "Любит кофе, настолки и длинные прогулки зимой.",
            "wishes": "",
            "budget_confirmed": "1",
        },
    )
    client.post("/_admin/reveal-now", data={"admin_token": "test-admin-token"})

    page = client.get("/_admin", params={"admin_token": "test-admin-token"})
    assert page.status_code == 200
    assert "Анна" in page.text
    assert "Борис" in page.text
    # пары не должны светиться
    assert "giver" not in page.text.lower()
    assert "recipient" not in page.text.lower()


def test_admin_not_shadowed_by_token_route(client: TestClient):
    resp = client.get("/_admin", params={"admin_token": "test-admin-token"})
    assert resp.status_code == 200
    assert "Ссылка не найдена" not in resp.text


def test_tma_unknown_token_404(client: TestClient):
    assert client.get("/tma/zzzzzzzz").status_code == 404


def test_demo_gallery(client: TestClient):
    resp = client.get("/_demo")
    assert resp.status_code == 200
    assert "Все" in resp.text
