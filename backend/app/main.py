"""FastAPI entry point for the Timetable Change Checker API."""

from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.auth import DemoUser, OutOfScope, UnknownUser, current_user, list_demo_users
from app.config import Programme, load_config
from app.db import DbStatus, check_db
from app.engine import resolve_selection, validate_selection
from app.rules.base import Report
from app.selections import SelectionRequest
from app.settings import settings
from app.state import UnknownRecord, get_state

# Fail fast: a bad curriculum file stops the API at startup with a ConfigError.
CONFIG = load_config(settings.config_dir)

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


@app.exception_handler(UnknownUser)
def unknown_user(_: Request, exc: UnknownUser) -> JSONResponse:
    return JSONResponse(status_code=401, content={"detail": str(exc)})


@app.exception_handler(UnknownRecord)
def unknown_record(_: Request, exc: UnknownRecord) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(OutOfScope)
def out_of_scope(_: Request, exc: OutOfScope) -> JSONResponse:
    return JSONResponse(status_code=403, content={"detail": str(exc)})


class UserOut(BaseModel):
    username: str
    display_name: str
    role: str
    teacher_code: str | None
    grades: list[int]


def _out(user: DemoUser) -> UserOut:
    return UserOut.model_validate(user, from_attributes=True)


@app.get("/demo/users")
def demo_users() -> list[UserOut]:
    """Users for the role switcher. Synthetic demo accounts, not real authentication."""
    return [_out(u) for u in list_demo_users()]


@app.get("/me")
def me(user: Annotated[DemoUser, Depends(current_user)]) -> UserOut:
    return _out(user)


class ProgrammeOut(Programme):
    code: str


@app.get("/curriculum/{programme}")
def curriculum(programme: str, _: Annotated[DemoUser, Depends(current_user)]) -> ProgrammeOut:
    """A programme's slots, allowed courses and lesson counts, read from config."""
    found = CONFIG.curriculum.programmes.get(programme)
    if found is None:
        raise HTTPException(status_code=404, detail=f"Unknown programme: {programme}")
    # total_lessons is computed in code, so the UI never adds lesson counts up itself.
    data = found.model_dump(exclude={"total_lessons"})
    return ProgrammeOut.model_validate({**data, "code": programme})


@app.post("/selections/validate")
def selections_validate(
    request: SelectionRequest, user: Annotated[DemoUser, Depends(current_user)]
) -> Report:
    """Check a subject choice against the curriculum and this year's sets. Saves nothing."""
    state = get_state()
    user.require_grade(resolve_selection(state, CONFIG, request).grade)
    return validate_selection(state, CONFIG, request)
