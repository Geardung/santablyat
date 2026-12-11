from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session


def _register(client: TestClient, name: str) -> None:
    r = client.post(
        "/register",
        data={
            "name": name,
            "about": "Люблю кофе, настолки и длинные прогулки зимой.",
            "wishes": "—",
            "budget_confirmed": "1",
        },
    )
    assert r.status_code == 200


def test_reshuffle_and_broadcast(client: TestClient, db_session: Session, monkeypatch):
    sent: list = []

    def fake_post(url, json=None, timeout=None):
        sent.append(json)

        class R:
            status_code = 200
            text = "ok"

        return R()

    import httpx
    from app.services import notify as notify_mod
    from types import SimpleNamespace

    monkeypatch.setattr(httpx, "post", fake_post)
    monkeypatch.setattr(
        notify_mod,
        "settings",
        SimpleNamespace(
            telegram_bot_token="t",
            base_url="https://santa.tedeshi.ru",
            admin_telegram_ids=(),
        ),
    )

    _register(client, "Анна")
    _register(client, "Борис")
    _register(client, "Вика")

    from app.models import Pair, Settings, User

    u1 = db_session.query(User).filter(User.name == "Анна").one()
    u2 = db_session.query(User).filter(User.name == "Борис").one()
    u1.telegram_id = 1
    u2.telegram_id = 2
    db_session.commit()

    row = db_session.query(Settings).first()
    row.reveal_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db_session.commit()

    client.get("/_admin", params={"admin_token": "test-admin-token"})  # warm
    # trigger assign via personal page
    t = u1.token
    client.get(f"/{t}")

    from app.models import Message
    db_session.add(Message(pair_id=db_session.query(Pair).first().id, sender_id=u1.id, body="старое"))
    db_session.commit()
    first_map = {p.giver_id: p.recipient_id for p in db_session.query(Pair).all()}
    assert first_map

    # детерминированно другая рассадка
    from app.services import state as state_mod

    def forward_cycle(ids):
        return [(ids[i], ids[(i + 1) % len(ids)]) for i in range(len(ids))]

    monkeypatch.setattr(state_mod, "make_derangement_pairs", forward_cycle)

    sent.clear()
    r = client.post("/_admin/reshuffle", data={"admin_token": "test-admin-token"}, follow_redirects=False)
    assert r.status_code == 303

    db_session.expire_all()
    second_map = {p.giver_id: p.recipient_id for p in db_session.query(Pair).all()}
    assert len(second_map) == 3
    assert second_map == dict(forward_cycle(sorted(first_map)))
    assert db_session.query(Message).count() == 0
    assert any("перетасованы" in (m.get("text") or "").lower() for m in sent)

    sent.clear()
    r = client.post(
        "/_admin/broadcast",
        data={"admin_token": "test-admin-token", "message": "Едем в горы, будьте готовы"},
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert any("Едем в горы" in (m.get("text") or "") for m in sent)
    # 2 linked telegram users
    assert len(sent) == 2
    for m in sent:
        assert m["reply_markup"]["inline_keyboard"][0][0]["text"] == "Открыть"
