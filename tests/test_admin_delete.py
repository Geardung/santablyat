from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session


def _create_user(client: TestClient, name: str) -> int:
    resp = client.post(
        "/_admin/users",
        data={
            "admin_token": "test-admin-token",
            "name": name,
            "about": "Любит кофе, настолки и длинные прогулки зимой.",
            "wishes": "Без сладкого",
        },
    )
    assert resp.status_code == 200

    from app.models import User
    from app.database import SessionLocal

    db = SessionLocal()
    try:
        user = db.query(User).filter(User.name == name).first()
        assert user is not None
        return user.id
    finally:
        db.close()


def test_delete_user_before_reveal(client: TestClient, db_session: Session):
    user_id = _create_user(client, "Лишний")
    resp = client.post(
        f"/_admin/users/{user_id}/delete",
        data={"admin_token": "test-admin-token"},
        follow_redirects=False,
    )
    assert resp.status_code == 303

    from app.models import User

    assert db_session.query(User).filter(User.id == user_id).first() is None


def test_delete_user_cascades_pairs_and_messages(client: TestClient, db_session: Session):
    u1 = _create_user(client, "Анна")
    u2 = _create_user(client, "Борис")

    client.post(
        "/_admin/reveal-now",
        data={"admin_token": "test-admin-token"},
        follow_redirects=False,
    )

    from app.models import User

    tokens = {}
    for name in ("Анна", "Борис"):
        user = db_session.query(User).filter(User.name == name).first()
        tokens[name] = user.token

    client.post(
        f"/{tokens['Анна']}/messages",
        data={"body": "У тебя аллергия на орехи?", "thread": "outgoing"},
    )

    resp = client.post(
        f"/_admin/users/{u1}/delete",
        data={"admin_token": "test-admin-token"},
        follow_redirects=True,
    )
    assert resp.status_code == 200

    from app.models import Message, Pair

    db_session.expire_all()
    assert db_session.query(User).filter(User.id == u1).first() is None
    remaining_pairs = db_session.query(Pair).filter(
        (Pair.giver_id == u1) | (Pair.recipient_id == u1)
    ).count()
    assert remaining_pairs == 0
    assert db_session.query(Message).filter(Message.sender_id == u1).count() == 0

    assert "удалена" in resp.text
