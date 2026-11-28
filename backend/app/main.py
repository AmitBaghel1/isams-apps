"""FastAPI entry point for the Timetable Change Checker API."""

from typing import Annotated, Literal

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.db import DbStatus, check_db
from app.settings import settings

app = FastAPI(title="Timetable Change Checker API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_methods=["*"],
    allow_headers=["*"],
)


class Health(BaseModel):
    status: Literal["ok"]
    db: Literal["ok", "down"]
    snapshot_version: int | None


@app.get("/health")
def health(db_status: Annotated[DbStatus, Depends(check_db)]) -> Health:
    return Health(
        status="ok",
        db="ok" if db_status.reachable else "down",
        snapshot_version=db_status.snapshot_version,
    )
