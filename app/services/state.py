from __future__ import annotations

import threading

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import to_utc_naive, utcnow_naive
from app.models import Pair, Settings, User
from app.services.lottery import make_derangement_pairs

_assign_lock = threading.Lock()


def get_settings_row(db: Session) -> Settings | None:
    return db.query(Settings).order_by(Settings.id).first()


def ensure_settings(db: Session) -> Settings:
    row = get_settings_row(db)
    if row is not None:
        return row

    from app.config import settings as app_settings

    row = Settings(reveal_at=app_settings.reveal_at, budget_rub=app_settings.budget_rub)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def is_revealed(db: Session) -> bool:
    row = get_settings_row(db)
    if row is None or row.reveal_at is None:
        return False
    return utcnow_naive() >= to_utc_naive(row.reveal_at)


def assign_pairs_if_needed(db: Session) -> bool:
    """Строит пары один раз, когда пора вскрывать. True если пары появились."""
    if not is_revealed(db):
        return False

    with _assign_lock:
        if db.query(Pair).first() is not None:
            return False

        users = db.query(User).order_by(User.id).all()
        if len(users) < 2:
            return False

        db.execute(text("BEGIN IMMEDIATE"))
        try:
            if db.query(Pair).first() is not None:
                db.rollback()
                return False
            pairs = make_derangement_pairs([u.id for u in users])
            for giver_id, recipient_id in pairs:
                db.add(Pair(giver_id=giver_id, recipient_id=recipient_id))
            db.commit()
        except Exception:
            db.rollback()
            raise

    from app.services.notify import broadcast_reveal

    broadcast_reveal(db)
    return True


def reshuffle_pairs(db: Session) -> int:
    """Пересобирает пары (деранж). Старые пары и переписки стираются. Возвращает число пар."""
    from app.models import Message

    with _assign_lock:
        db.execute(text("BEGIN IMMEDIATE"))
        try:
            db.query(Message).delete(synchronize_session=False)
            db.query(Pair).delete(synchronize_session=False)
            db.commit()
        except Exception:
            db.rollback()
            raise

        users = db.query(User).order_by(User.id).all()
        if len(users) < 2:
            return 0

        db.execute(text("BEGIN IMMEDIATE"))
        try:
            pairs = make_derangement_pairs([u.id for u in users])
            for giver_id, recipient_id in pairs:
                db.add(Pair(giver_id=giver_id, recipient_id=recipient_id))
            db.commit()
        except Exception:
            db.rollback()
            raise

    from app.services.notify import broadcast_to_all

    broadcast_to_all(db, "Пары перетасованы. Зайди и глянь, кому теперь даришь.")
    return len(users)
