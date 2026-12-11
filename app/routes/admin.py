from __future__ import annotations

import hmac
import re

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.config import parse_reveal_at, settings as app_settings, utcnow_naive
from app.database import get_db
from app.templating import templates
from app.models import Message, Pair, Settings, User
from app.services import generate_token
from app.services.notify import notify_profile_linked, broadcast_to_all
from app.services.state import assign_pairs_if_needed, ensure_settings, is_revealed, reshuffle_pairs

router = APIRouter(prefix="/_admin")

NAME_RE = re.compile(r"^[\w\s.\-]{2,64}$", re.UNICODE)


def _require_admin(admin_token: str | None) -> None:
    if not app_settings.admin_token:
        raise HTTPException(status_code=404, detail="Админка выключена")
    if not admin_token or not hmac.compare_digest(admin_token, app_settings.admin_token):
        raise HTTPException(status_code=403, detail="Неверный токен")


def _ctx(db: Session, admin_token: str, **extra) -> dict:
    cfg = ensure_settings(db)
    users = db.query(User).order_by(User.id.asc()).all()
    data = {
        "admin_token": admin_token,
        "reveal_at": cfg.reveal_at,
        "budget_rub": cfg.budget_rub,
        "users": users,
        "user_count": len(users),
        "revealed": is_revealed(db),
        "app_base": app_settings.base_url,
        "error": None,
        "notice": None,
    }
    data.update(extra)
    return data


@router.get("", response_class=HTMLResponse)
def admin_page(
    request: Request,
    admin_token: str | None = None,
    done: str | None = None,
    name: str | None = None,
    count: int | None = None,
    db: Session = Depends(get_db),
) -> HTMLResponse:
    _require_admin(admin_token)
    notice = None
    if done == "reveal":
        notice = "Пары вскрыты"
    elif done == "tg":
        notice = "Telegram ID обновлён"
    elif done == "deleted":
        notice = f"Анкета «{name or 'участник'}» удалена"
    elif done == "reshuffled":
        notice = f"Пары перетасованы, участников: {count}"
    elif done == "broadcast":
        notice = f"Рассылка ушла, получателей: {count}"
    elif done == "broadcast_empty":
        notice = "Пустое сообщение — нечего слать"
    return templates.TemplateResponse(
        request, "admin.html", _ctx(db, admin_token or "", notice=notice)
    )


@router.post("", response_class=HTMLResponse)
def admin_save(
    request: Request,
    admin_token: str = Form(...),
    reveal_at: str = Form(...),
    budget_rub: int = Form(1000),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    _require_admin(admin_token)
    cfg = ensure_settings(db)

    parsed = parse_reveal_at(reveal_at)
    if parsed is None:
        return templates.TemplateResponse(
            request,
            "admin.html",
            _ctx(db, admin_token, error="Неверный формат даты. Пример: 2026-12-20T18:00:00+03:00"),
            status_code=400,
        )

    cfg.reveal_at = parsed
    cfg.budget_rub = budget_rub
    db.commit()
    return templates.TemplateResponse(
        request,
        "admin.html",
        _ctx(db, admin_token, notice="Настройки сохранены"),
    )


@router.post("/reveal-now")
def admin_reveal_now(
    request: Request,
    admin_token: str = Form(...),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    _require_admin(admin_token)
    cfg = ensure_settings(db)
    cfg.reveal_at = utcnow_naive()
    db.commit()
    assign_pairs_if_needed(db)
    return RedirectResponse(url=f"/_admin?admin_token={admin_token}&done=reveal", status_code=303)


@router.post("/users")
def admin_create_user(
    request: Request,
    admin_token: str = Form(...),
    name: str = Form(...),
    telegram_id: str = Form(""),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    _require_admin(admin_token)
    ensure_settings(db)

    name = name.strip()
    error = None

    if not NAME_RE.match(name):
        error = "Имя: 2–64 символа."

    tg_id = None
    raw_tg = telegram_id.strip()
    if raw_tg:
        if not (raw_tg.isascii() and raw_tg.isdecimal() and len(raw_tg) <= 20):
            error = error or "Telegram ID — только цифры."
        else:
            tg_id = int(raw_tg)

    if error:
        return templates.TemplateResponse(
            request,
            "admin.html",
            _ctx(db, admin_token, error=error),
            status_code=400,
        )

    token = generate_token()
    while db.query(User).filter(User.token == token).first() is not None:
        token = generate_token()

    if tg_id is not None and db.query(User).filter(User.telegram_id == tg_id).first():
        tg_id = None

    # Анкету человек заполнит сам по ссылке
    user = User(
        token=token,
        name=name,
        about="",
        wishes="",
        budget_confirmed=0,
        telegram_id=tg_id,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    if user.telegram_id:
        notify_profile_linked(user.telegram_id, user.name, user.token)

    share_url = f"{app_settings.base_url}/{user.token}"
    return templates.TemplateResponse(
        request,
        "admin.html",
        _ctx(
            db,
            admin_token,
            notice=f"Участник «{user.name}» создан",
            created_link=share_url,
        ),
    )


@router.post("/reshuffle")
def admin_reshuffle(
    request: Request,
    admin_token: str = Form(...),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    _require_admin(admin_token)
    n = reshuffle_pairs(db)
    return RedirectResponse(
        url=f"/_admin?admin_token={admin_token}&done=reshuffled&count={n}",
        status_code=303,
    )


@router.post("/broadcast")
def admin_broadcast(
    request: Request,
    admin_token: str = Form(...),
    message: str = Form(...),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    _require_admin(admin_token)
    text = message.strip()
    if not text:
        return RedirectResponse(
            url=f"/_admin?admin_token={admin_token}&done=broadcast_empty",
            status_code=303,
        )
    if len(text) > 3500:
        text = text[:3500]
    sent = broadcast_to_all(db, text)
    return RedirectResponse(
        url=f"/_admin?admin_token={admin_token}&done=broadcast&count={sent}",
        status_code=303,
    )


@router.post("/users/{user_id}/telegram")
def admin_set_telegram(
    request: Request,
    user_id: int,
    admin_token: str = Form(...),
    telegram_id: str = Form(""),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    _require_admin(admin_token)
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="user not found")

    raw = telegram_id.strip()
    if not raw:
        user.telegram_id = None
    elif raw.isascii() and raw.isdecimal() and len(raw) <= 20:
        candidate = int(raw)
        other = db.query(User).filter(User.telegram_id == candidate, User.id != user.id).first()
        user.telegram_id = None if other else candidate
    db.commit()
    if user.telegram_id:
        notify_profile_linked(user.telegram_id, user.name, user.token)
    return RedirectResponse(url=f"/_admin?admin_token={admin_token}&done=tg", status_code=303)


@router.post("/users/{user_id}/delete")
def admin_delete_user(
    request: Request,
    user_id: int,
    admin_token: str = Form(...),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    _require_admin(admin_token)
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="user not found")

    name = user.name

    pairs = db.query(Pair).filter(
        (Pair.giver_id == user.id) | (Pair.recipient_id == user.id)
    ).all()
    pair_ids = [p.id for p in pairs]
    if pair_ids:
        db.query(Message).filter(Message.pair_id.in_(pair_ids)).delete(synchronize_session=False)
    db.query(Message).filter(Message.sender_id == user.id).delete(synchronize_session=False)
    for pair in pairs:
        db.delete(pair)
    db.delete(user)
    db.commit()

    return RedirectResponse(
        url=f"/_admin?admin_token={admin_token}&done=deleted&name={name}",
        status_code=303,
    )
