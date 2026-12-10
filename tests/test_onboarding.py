from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session


def test_admin_quick_create_and_self_fill(client: TestClient, db_session: Session):
    resp = client.post(
        "/_admin/users",
        data={"admin_token": "test-admin-token", "name": "Санёчек", "telegram_id": "777"},
    )
    assert resp.status_code == 200
    assert "Санёчек" in resp.text
    assert "ждём анкету" in resp.text

    from app.models import User

    user = db_session.query(User).filter(User.name == "Санёчек").one()
    assert user.about == ""
    assert user.budget_confirmed == 0
    assert user.telegram_id == 777

    # по ссылке — форма заполнения
    page = client.get(f"/{user.token}")
    assert page.status_code == 200
    assert "Заполни" in page.text
    assert "О себе подробно" in page.text

    # заполняет сам
    done = client.post(
        f"/{user.token}/update",
        data={
            "name": "Санёчек",
            "about": "Люблю хоккей, шаурму и длинные прогулки зимой.",
            "wishes": "Без сладкого",
            "budget_confirmed": "1",
        },
    )
    assert done.status_code == 200
    assert "Твоя анкета" in done.text
    assert "Люблю хоккей" in done.text

    db_session.refresh(user)
    assert user.budget_confirmed == 1
    assert "хоккей" in user.about
