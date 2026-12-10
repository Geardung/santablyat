from __future__ import annotations

from fastapi import APIRouter

from app.routes import admin, api, demo, public
from app.routes import personal as personal_routes

api_router = APIRouter()

# Литеральные пути — до catch-all /{token}
api_router.include_router(public.router)
api_router.include_router(demo.router)
api_router.include_router(admin.router)
api_router.include_router(api.router)
api_router.include_router(personal_routes.router)
