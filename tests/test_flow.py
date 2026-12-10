from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session


def _register(client: TestClient, db: Session, name: str = "Иван") -> str:
    resp = client.post(
        "/register",
        data={
            "name": name,
            "about": "Люблю кофе, настолки и длинные прогулки зимой.",
            "wishes": "Без сладкого, пожалуйста.",
            "budget_confirmed": "1",
            "contact": "",
        },
    )
    assert resp.status_code == 200
    assert "Твоя ссылка" in resp.text

    from app.models import User

    user = db.query(User).filter(User.name == name).order_by(User.id.desc()).first()
    assert user is not None
    db.refresh(user)
    return user.token


def _set_reveal(db: Session, when: datetime) -> None:
    from app.models import Settings

    row = db.query(Settings).first()
    if row is None:
        row = Settings(reveal_at=when, budget_rub=1000)
        db.add(row)
    else:
        row.reveal_at = when
    db.commit()


def test_register_and_page_before_reveal(client: TestClient, db_session: Session):
    token = _register(client, db_session)
    page = client.get(f"/{token}")
    assert page.status_code == 200
    assert "Ждём" in page.text
    assert "Вскрытие" in page.text
    assert "Кому дарим подарок" not in page.text


def test_unknown_token_404(client: TestClient):
    assert client.get("/zzzzzzzz").status_code == 404


def test_reveal_shows_recipient_and_messages(client: TestClient, db_session: Session):
    t1 = _register(client, db_session, name="Анна")
    t2 = _register(client, db_session, name="Борис")

    _set_reveal(db_session, datetime.now(timezone.utc) - timedelta(minutes=1))

    p1 = client.get(f"/{t1}")
    p2 = client.get(f"/{t2}")
    assert p1.status_code == 200
    assert p2.status_code == 200
    assert "Кому дарим подарок" in p1.text
    assert "Кому дарим подарок" in p2.text

    # t1 пишет своему получателю (ветка outgoing)
    send = client.post(
        f"/{t1}/messages",
        data={"body": "У тебя есть аллергия на орехи?", "thread": "outgoing"},
    )
    assert send.status_code == 200
    assert "У тебя есть аллергия" in send.text

    # Получатель видит письмо в ветке «ваш Санта»
    p2b = client.get(f"/{t2}")
    assert "У тебя есть аллергия" in p2b.text
    assert "Санта" in p2b.text

    # и может ответить
    reply = client.post(
        f"/{t2}/messages",
        data={"body": "Только на креветки.", "thread": "incoming"},
    )
    assert reply.status_code == 200
    assert "Только на креветки" in reply.text

    p1b = client.get(f"/{t1}")
    assert "Только на креветки" in p1b.text


def test_two_threads_are_independent(client: TestClient, db_session: Session):
    t1 = _register(client, db_session, name="Анна")
    t2 = _register(client, db_session, name="Борис")
    _set_reveal(db_session, datetime.now(timezone.utc) - timedelta(minutes=1))

    client.post(
        f"/{t1}/messages",
        data={"body": "Письмо моему получателю", "thread": "outgoing"},
    )
    page = client.get(f"/{t1}")
    assert "Письмо моему получателю" in page.text
    # во входящей ветке своё письмо не дублируется
    assert page.text.count("Письмо моему получателю") == 1


def test_message_before_reveal_forbidden(client: TestClient, db_session: Session):
    token = _register(client, db_session)
    resp = client.post(f"/{token}/messages", data={"body": "привет"})
    assert resp.status_code == 403


def test_register_requires_budget(client: TestClient):
    resp = client.post(
        "/register",
        data={
            "name": "Пётр",
            "about": "Достаточно подробный рассказ о себе здесь.",
            "wishes": "",
            "budget_confirmed": "",
        },
    )
    assert resp.status_code == 400
    assert "бюджета" in resp.text


def test_update_profile(client: TestClient, db_session: Session):
    token = _register(client, db_session, name="Олег")
    resp = client.post(
        f"/{token}/update",
        data={
            "name": "Олег Обновлённый",
            "about": "Теперь я люблю чай, а не кофе, и коллекционирую открытки.",
            "wishes": "Чай, книги о путешествиях.",
            "budget_confirmed": "1",
        },
    )
    assert resp.status_code == 200
    assert "Олег Обновлённый" in resp.text
