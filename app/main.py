from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.database import engine
from app.routes import api_router
from app.services.migrations import run_migrations
from app.services.state import ensure_settings
from app.database import SessionLocal


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Вместо create_all: только Alembic, чтобы новые сборки не руинили продовые данные
    run_migrations(settings.database_url, settings.data_dir)

    db = SessionLocal()
    try:
        ensure_settings(db)
    finally:
        db.close()
    yield


app = FastAPI(title="Тайный Санта", lifespan=lifespan, docs_url=None, redoc_url=None)


@app.get("/healthz")
def healthz() -> dict:
    return {"status": "ok"}


app.include_router(api_router)
app.mount("/static", StaticFiles(directory="app/static"), name="static")
