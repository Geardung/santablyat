from __future__ import annotations

import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.services import generate_token
from app.services.state import ensure_settings

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")

NAME_RE = re.compile(r"^[\w\s.\-]{2,64}$", re.UNICODE)


@router.get("/", response_class=HTMLResponse)
def index(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    cfg = ensure_settings(db)
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "reveal_at": cfg.reveal_at,
            "budget_rub": cfg.budget_rub,
            "base_url": request.base_url,
        },
    )


@router.get("/register", response_class=HTMLResponse)
def register_form(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    cfg = ensure_settings(db)
    return templates.TemplateResponse(
        request,
        "register.html",
        {
            "budget_rub": cfg.budget_rub,
            "reveal_at": cfg.reveal_at,
            "errors": {},
            "form": {},
        },
    )


@router.post("/register", response_class=HTMLResponse)
def register_submit(
    request: Request,
    name: str = Form(...),
    about: str = Form(...),
    wishes: str = Form(""),
    budget_confirmed: str = Form(""),
    contact: str = Form(""),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    cfg = ensure_settings(db)
    form = {
        "name": name.strip(),
        "about": about.strip(),
        "wishes": wishes.strip(),
        "budget_confirmed": budget_confirmed,
        "contact": contact.strip(),
    }
    errors: dict[str, str] = {}

    if not NAME_RE.match(form["name"]):
        errors["name"] = "Имя: 2–64 символа, буквы, цифры, пробелы, дефис и точка."
    if not (10 <= len(form["about"]) <= 2000):
        errors["about"] = "Расскажите о себе: от 10 до 2000 символов."
    if len(form["wishes"]) > 2000:
        errors["wishes"] = "Пожелания: не длиннее 2000 символов."
    if not budget_confirmed:
        errors["budget_confirmed"] = "Нужно подтвердить знание бюджета."

    if errors:
        return templates.TemplateResponse(
            request,
            "register.html",
            {
                "budget_rub": cfg.budget_rub,
                "reveal_at": cfg.reveal_at,
                "errors": errors,
                "form": form,
            },
            status_code=400,
        )

    token = generate_token()
    while db.query(User).filter(User.token == token).first() is not None:
        token = generate_token()

    telegram_id = None
    contact_value = form["contact"].strip()
    if contact_value:
        # Telegram ID — только ASCII-цифры; @username не подставляем как id
        if contact_value.isascii() and contact_value.isdecimal() and 1 <= len(contact_value) <= 20:
            telegram_id = int(contact_value)
            if db.query(User).filter(User.telegram_id == telegram_id).first():
                telegram_id = None

    user = User(
        token=token,
        name=form["name"],
        about=form["about"],
        wishes=form["wishes"] or "—",
        budget_confirmed=1,
        telegram_id=telegram_id,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    return templates.TemplateResponse(
        request,
        "registered.html",
        {
            "user": user,
            "reveal_at": cfg.reveal_at,
            "budget_rub": cfg.budget_rub,
            "share_url": f"{request.base_url}{user.token}",
            "bot_url": None,
        },
    )
