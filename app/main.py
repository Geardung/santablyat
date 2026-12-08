from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.database import SessionLocal, engine
from app.models import Base
from app.routes import api_router
from app.services.state import ensure_settings


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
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
