from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import daily, practice, weekly
from app.api import router
from app.config import get_settings
from app.db import create_all


@asynccontextmanager
async def lifespan(_: FastAPI):
    if get_settings().database_url.startswith("sqlite"):  # tests only; Postgres uses Alembic
        await create_all()
    yield


app = FastAPI(title="DevPulse AI", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:3001"],  # local dev only
    allow_methods=["GET", "POST", "PUT"],
    allow_headers=["Authorization", "Content-Type"],
)
app.include_router(router)
app.include_router(practice.router)
app.include_router(daily.router)
app.include_router(weekly.router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
