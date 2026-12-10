from __future__ import annotations

import re

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.templating import templates
from app.models import Message, Pair, User
from app.services.notify import notify_new_message
from app.services.state import assign_pairs_if_needed, ensure_settings, is_revealed

router = APIRouter()

TOKEN_RE = re.compile(r"^[a-z0-9]{6,16}$")


def _get_user_or_404(db: Session, token: str) -> User:
    if not TOKEN_RE.match(token):
        raise HTTPException(status_code=404, detail="Ссылка не найдена")
    user = db.query(User).filter(User.token == token).first()
    if user is None:
        raise HTTPException(status_code=404, detail="Ссылка не найдена")
    return user


def _thread_messages(db: Session, pair: Pair, viewer_id: int) -> list[dict]:
    other_label = "Получатель" if pair.giver_id == viewer_id else "Санта"
    rows = (
        db.query(Message)
        .filter(Message.pair_id == pair.id)
        .order_by(Message.created_at.asc(), Message.id.asc())
        .all()
    )
    out: list[dict] = []
    for row in rows:
        out.append(
            {
                "body": row.body,
                "created_at": row.created_at,
                "role": "Вы" if row.sender_id == viewer_id else other_label,
                "own": row.sender_id == viewer_id,
            }
        )
    return out


def _page_context(
    db: Session,
    user: User,
    request: Request,
    message_error: str | None = None,
) -> dict:
    cfg = ensure_settings(db)
    assign_pairs_if_needed(db)
    revealed = is_revealed(db)

    giving: Pair | None = None
    receiving: Pair | None = None
    recipient: User | None = None
    outgoing: list[dict] = []
    incoming: list[dict] = []

    if revealed:
        giving = db.query(Pair).filter(Pair.giver_id == user.id).first()
        receiving = db.query(Pair).filter(Pair.recipient_id == user.id).first()
        if giving is not None:
            recipient = db.get(User, giving.recipient_id)
            outgoing = _thread_messages(db, giving, user.id)
        if receiving is not None:
            incoming = _thread_messages(db, receiving, user.id)

    return {
        "user": user,
        "reveal_at": cfg.reveal_at,
        "budget_rub": cfg.budget_rub,
        "revealed": revealed,
        "recipient": recipient,
        "giving": giving,
        "receiving": receiving,
        "outgoing": outgoing,
        "incoming": incoming,
        "share_url": str(request.base_url).rstrip("/") + f"/{user.token}",
        "message_error": message_error,
        "profile_complete": bool(user.about and user.budget_confirmed),
    }


@router.get("/{token}", response_class=HTMLResponse)
def personal_page(request: Request, token: str, db: Session = Depends(get_db)) -> HTMLResponse:
    user = _get_user_or_404(db, token)
    return templates.TemplateResponse(request, "personal.html", _page_context(db, user, request))


@router.post("/{token}/update", response_class=HTMLResponse)
def update_profile(
    request: Request,
    token: str,
    name: str = Form(...),
    about: str = Form(...),
    wishes: str = Form(""),
    budget_confirmed: str = Form(""),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    user = _get_user_or_404(db, token)
    name = name.strip()
    about = about.strip()
    wishes = wishes.strip() or "—"

    error: str | None = None
    if not (2 <= len(name) <= 64) or not re.match(r"^[\w\s.\-]{2,64}$", name, re.UNICODE):
        error = "Имя: 2–64 символа, буквы, цифры, пробелы, дефис и точка."
    elif not (10 <= len(about) <= 2000):
        error = "О себе: 10–2000 символов."
    elif len(wishes) > 2000:
        error = "Пожелания: не длиннее 2000 символов."
    elif not budget_confirmed:
        error = "Нужно подтвердить знание бюджета."

    if error:
        return templates.TemplateResponse(
            request,
            "personal.html",
            _page_context(db, user, request, message_error=error),
            status_code=400,
        )

    user.name = name
    user.about = about
    user.wishes = wishes
    user.budget_confirmed = 1
    db.commit()
    return templates.TemplateResponse(
        request, "personal.html", _page_context(db, user, request)
    )


@router.post("/{token}/messages", response_class=HTMLResponse)
def send_message(
    request: Request,
    token: str,
    body: str = Form(...),
    thread: str = Form("outgoing"),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    user = _get_user_or_404(db, token)

    if not is_revealed(db):
        raise HTTPException(status_code=403, detail="Переписка откроется после даты вскрытия")

    assign_pairs_if_needed(db)
    if thread == "incoming":
        pair = db.query(Pair).filter(Pair.recipient_id == user.id).first()
    else:
        pair = db.query(Pair).filter(Pair.giver_id == user.id).first()
        thread = "outgoing"

    if pair is None:
        return templates.TemplateResponse(
            request,
            "personal.html",
            _page_context(db, user, request, message_error="Пара ещё не назначена"),
            status_code=409,
        )

    body = body.strip()
    if not body:
        return templates.TemplateResponse(
            request,
            "personal.html",
            _page_context(db, user, request, message_error="Сообщение не может быть пустым"),
            status_code=400,
        )
    if len(body) > 1000:
        return templates.TemplateResponse(
            request,
            "personal.html",
            _page_context(db, user, request, message_error="Не длиннее 1000 символов"),
            status_code=400,
        )

    db.add(Message(pair_id=pair.id, sender_id=user.id, body=body))
    db.commit()

    other_id = pair.recipient_id if thread == "outgoing" else pair.giver_id
    other = db.get(User, other_id)
    if other is not None:
        notify_new_message(other.telegram_id, body, other.token)

    return templates.TemplateResponse(
        request, "personal.html", _page_context(db, user, request)
    )
