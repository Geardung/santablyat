from __future__ import annotations

from fastapi.templating import Jinja2Templates

from app.config import format_msk, format_msk_iso

templates = Jinja2Templates(directory="app/templates")
templates.env.filters["msk"] = lambda dt: format_msk(dt)
templates.env.filters["msk_date"] = lambda dt: format_msk(dt, "%d.%m %H:%M")
templates.env.filters["msk_iso"] = lambda dt: format_msk_iso(dt)
