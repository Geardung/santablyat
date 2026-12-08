from __future__ import annotations

import hmac
from datetime import datetime

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.config import parse_reveal_at, settings as app_settings
from app.database import get_db
from app.models import Pair, User
from app.services.state import ensure_settings, is_revealed

router = APIRouter(prefix="/_admin")
templates = Jinja2Templates(directory="app/templates")


def _require_admin(admin_token: str | None) -> None:
    if not app_settings.admin_token:
        raise HTTPException(status_code=404, detail="Админка выключена")
    if not admin_token or not hmac.compare_digest(admin_token, app_settings.admin_token):
        raise HTTPException(status_code=403, detail="Неверный токен")


@router.get("", response_class=HTMLResponse)
def admin_page(
    request: Request,
    admin_token: str | None = None,
    db: Session = Depends(get_db),
) -> HTMLResponse:
    _require_admin(admin_token)
    cfg = ensure_settings(db)
    users = db.query(User).count()
    pairs = db.query(Pair).count()
    return templates.TemplateResponse(
        request,
        "admin.html",
        {
            "admin_token": admin_token or "",
            "reveal_at": cfg.reveal_at,
            "budget_rub": cfg.budget_rub,
            "users": users,
            "pairs": pairs,
            "revealed": is_revealed(db),
            "error": None,
        },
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

    try:
        parsed = parse_reveal_at(reveal_at)
        if parsed is None:
            raise ValueError("empty")
    except ValueError:
        return templates.TemplateResponse(
            request,
            "admin.html",
            {
                "admin_token": admin_token,
                "reveal_at": cfg.reveal_at,
                "budget_rub": cfg.budget_rub,
                "users": db.query(User).count(),
                "pairs": db.query(Pair).count(),
                "revealed": is_revealed(db),
                "error": "Неверный формат даты. Ожидается ISO 8601, например 2026-12-20T18:00:00+03:00",
            },
            status_code=400,
        )

    cfg.reveal_at = parsed
    cfg.budget_rub = budget_rub
    db.commit()

    users = db.query(User).count()
    pairs = db.query(Pair).count()
    return templates.TemplateResponse(
        request,
        "admin.html",
        {
            "admin_token": admin_token,
            "reveal_at": cfg.reveal_at,
            "budget_rub": cfg.budget_rub,
            "users": users,
            "pairs": pairs,
            "revealed": is_revealed(db),
            "error": None,
        },
    )
