from __future__ import annotations

import os
import tempfile
from pathlib import Path

# Окружение должно быть готово до импорта app.*
_TMP = Path(tempfile.mkdtemp(prefix="santablyat-test-"))
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP / 'test.db'}"
os.environ["DATA_DIR"] = str(_TMP)
os.environ["ADMIN_TOKEN"] = "test-admin-token"
os.environ["TELEGRAM_BOT_TOKEN"] = ""
os.environ["REVEAL_AT"] = ""
os.environ["BASE_URL"] = "https://santa.tedeshi.ru"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture()
def client():
    from app.database import SessionLocal, engine
    from app.main import app
    from app.models import Base, Message, Pair, Settings, User

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        for model in (Message, Pair, User, Settings):
            db.query(model).delete()
        db.commit()
    finally:
        db.close()

    with TestClient(app) as c:
        yield c


@pytest.fixture()
def db_session():
    from app.database import SessionLocal

    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
