from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

router = APIRouter()
from app.templating import templates


@router.get("/_demo", response_class=HTMLResponse)
def demo_gallery(request: Request) -> HTMLResponse:
    """Галерея всех фаз интерфейса — для просмотра дизайна."""
    return templates.TemplateResponse(request, "demo.html", {"budget_rub": 1000})
