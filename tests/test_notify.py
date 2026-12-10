from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx

from app.config import parse_admin_telegram_ids
from app.services import notify as notify_mod
from app.services.notify import (
    BUTTON_OPEN,
    REVEAL_TEXT,
    notify_new_message,
    notify_user,
)
from app.services.state import assign_pairs_if_needed


def test_parse_admin_telegram_ids():
    assert parse_admin_telegram_ids("1, 22,abc,33") == (1, 22, 33)
    assert parse_admin_telegram_ids(None) == ()


def _patch_settings(monkeypatch) -> None:
    monkeypatch.setattr(
        notify_mod,
        "settings",
        SimpleNamespace(
            telegram_bot_token="test-token",
            base_url="https://santa.tedeshi.ru",
            admin_telegram_ids=(999,),
        ),
    )


def test_notify_user_sends_inline_button(monkeypatch):
    captured: dict = {}

    def fake_post(url, json=None, timeout=None):
        captured["url"] = url
        captured["json"] = json

        class Resp:
            status_code = 200
            text = "ok"

        return Resp()

    _patch_settings(monkeypatch)
    monkeypatch.setattr(httpx, "post", fake_post)

    notify_user(42, "hello", "Открыть", "https://santa.tedeshi.ru/abc")

    assert captured["json"]["chat_id"] == 42
    assert captured["json"]["text"] == "hello"
    assert captured["json"]["reply_markup"] == {
        "inline_keyboard": [[{"text": "Открыть", "url": "https://santa.tedeshi.ru/abc"}]]
    }


def test_notify_includes_message_body(monkeypatch):
    captured: dict = {}

    def fake_post(url, json=None, timeout=None):
        captured["json"] = json

        class Resp:
            status_code = 200
            text = "ok"

        return Resp()

    _patch_settings(monkeypatch)
    monkeypatch.setattr(httpx, "post", fake_post)

    notify_new_message(7, "У тебя есть аллергия на орехи?", "tok12345")

    text = captured["json"]["text"]
    assert "анонимное сообщение" in text
    assert "У тебя есть аллергия на орехи?" in text
    button = captured["json"]["reply_markup"]["inline_keyboard"][0][0]
    assert button["text"] == BUTTON_OPEN
    assert button["url"].endswith("/tok12345")


def _register(client, db, name: str) -> str:
    resp = client.post(
        "/register",
        data={
            "name": name,
            "about": "Люблю кофе, настолки и длинные прогулки зимой.",
            "wishes": "—",
            "budget_confirmed": "1",
            "contact": "",
        },
    )
    assert resp.status_code == 200
    from app.models import User

    user = db.query(User).filter(User.name == name).order_by(User.id.desc()).first()
    db.refresh(user)
    return user.token


def test_reveal_broadcast_and_message_body(monkeypatch, client, db_session):
    sent: list[dict] = []

    def fake_post(url, json=None, timeout=None):
        sent.append(json)

        class Resp:
            status_code = 200
            text = "ok"

        return Resp()

    _patch_settings(monkeypatch)
    monkeypatch.setattr(httpx, "post", fake_post)

    t1 = _register(client, db_session, "Анна")
    t2 = _register(client, db_session, "Борис")

    from app.models import Settings, User

    u1 = db_session.query(User).filter(User.token == t1).one()
    u2 = db_session.query(User).filter(User.token == t2).one()
    u1.telegram_id = 111
    u2.telegram_id = 222
    db_session.commit()

    row = db_session.query(Settings).first()
    if row is None:
        row = Settings(reveal_at=None, budget_rub=1000)
        db_session.add(row)
        db_session.commit()
        db_session.refresh(row)
    row.reveal_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db_session.commit()

    assert assign_pairs_if_needed(db_session) is True

    reveal_msgs = [m for m in sent if m.get("text") == REVEAL_TEXT]
    assert len(reveal_msgs) == 2
    assert {m["chat_id"] for m in reveal_msgs} == {111, 222}
    for m in reveal_msgs:
        assert m["reply_markup"]["inline_keyboard"][0][0]["text"] == BUTTON_OPEN

    sent.clear()
    resp = client.post(
        f"/{t1}/messages",
        data={"body": "Купи себе шоколадку от меня", "thread": "outgoing"},
    )
    assert resp.status_code == 200

    assert len(sent) == 1
    assert sent[0]["chat_id"] == 222
    assert "Купи себе шоколадку от меня" in sent[0]["text"]
    assert sent[0]["reply_markup"]["inline_keyboard"][0][0]["url"].endswith(f"/{t2}")
