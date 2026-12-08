from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Message, Pair, User
from app.services.notify import notify_user
from app.services.state import assign_pairs_if_needed, ensure_settings, is_revealed

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")

TOKEN_RE = re.compile(r"^[a-z0-9]{6,16}$")


class MessageIn(BaseModel):
    body: str = Field(min_length=1, max_length=1000)
    thread: str = Field(default="outgoing")


def _user(db: Session, token: str) -> User:
    if not TOKEN_RE.match(token):
        raise HTTPException(status_code=404, detail="not found")
    user = db.query(User).filter(User.token == token).first()
    if user is None:
        raise HTTPException(status_code=404, detail="not found")
    return user


def _thread(db: Session, pair: Pair, viewer_id: int) -> list[dict]:
    other = "recipient" if pair.giver_id == viewer_id else "santa"
    rows = (
        db.query(Message)
        .filter(Message.pair_id == pair.id)
        .order_by(Message.created_at.asc(), Message.id.asc())
        .all()
    )
    return [
        {
            "body": row.body,
            "created_at": row.created_at.isoformat() + "Z",
            "role": "me" if row.sender_id == viewer_id else other,
            "own": row.sender_id == viewer_id,
        }
        for row in rows
    ]


@router.get("/tma/{token}", response_class=HTMLResponse)
def tma_shell(request: Request, token: str, db: Session = Depends(get_db)) -> HTMLResponse:
    _user(db, token)
    return templates.TemplateResponse(request, "tma.html", {"token": token})


@router.get("/api/me/{token}")
def api_me(token: str, db: Session = Depends(get_db)) -> dict:
    user = _user(db, token)
    cfg = ensure_settings(db)
    assign_pairs_if_needed(db)
    revealed = is_revealed(db)

    recipient = None
    outgoing: list[dict] = []
    incoming: list[dict] = []
    if revealed:
        giving = db.query(Pair).filter(Pair.giver_id == user.id).first()
        receiving = db.query(Pair).filter(Pair.recipient_id == user.id).first()
        if giving is not None:
            rec = db.get(User, giving.recipient_id)
            if rec:
                recipient = {"name": rec.name, "about": rec.about, "wishes": rec.wishes}
            outgoing = _thread(db, giving, user.id)
        if receiving is not None:
            incoming = _thread(db, receiving, user.id)

    return {
        "name": user.name,
        "about": user.about,
        "wishes": user.wishes,
        "reveal_at": (cfg.reveal_at.isoformat() + "Z") if cfg.reveal_at else None,
        "budget_rub": cfg.budget_rub,
        "revealed": revealed,
        "recipient": recipient,
        "outgoing": outgoing,
        "incoming": incoming,
        "token": token,
    }


@router.post("/api/messages/{token}")
def api_send_message(token: str, payload: MessageIn, db: Session = Depends(get_db)) -> dict:
    user = _user(db, token)
    if not is_revealed(db):
        raise HTTPException(status_code=403, detail="closed")
    assign_pairs_if_needed(db)

    if payload.thread == "incoming":
        pair = db.query(Pair).filter(Pair.recipient_id == user.id).first()
    else:
        pair = db.query(Pair).filter(Pair.giver_id == user.id).first()

    if pair is None:
        raise HTTPException(status_code=409, detail="no pair")

    body = payload.body.strip()
    if not body:
        raise HTTPException(status_code=400, detail="empty")
    if len(body) > 1000:
        raise HTTPException(status_code=400, detail="too long")

    msg = Message(pair_id=pair.id, sender_id=user.id, body=body)
    db.add(msg)
    db.commit()
    db.refresh(msg)

    other_id = pair.recipient_id if payload.thread != "incoming" else pair.giver_id
    other = db.get(User, other_id)
    if other is not None:
        notify_user(other.telegram_id, "Тайный Санта: вам пришло новое анонимное сообщение.")

    return {
        "id": msg.id,
        "body": msg.body,
        "created_at": msg.created_at.isoformat() + "Z",
        "role": "me",
        "own": True,
        "thread": "incoming" if payload.thread == "incoming" else "outgoing",
    }
