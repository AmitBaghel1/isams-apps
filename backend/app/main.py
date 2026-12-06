"""FastAPI entry point for the Timetable Change Checker API."""

from typing import Annotated, Literal

from fastapi import Body, Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from app import approval, demo
from app.approval import StaleSnapshot
from app.auth import (
    DemoUser,
    OutOfScope,
    UnknownUser,
    current_user,
    list_demo_users,
    signed_in_email,
)
from app.config import Programme, load_config
from app.db import DbStatus, check_db
from app.engine import resolve_selection, validate_selection
from app.llm import provider as llm
from app.llm.explain import explain
from app.llm.parse import ParseFailed, parse
from app.moves import (
    BadMove,
    MoveRequest,
    list_sets,
    save_move,
    student_timetable,
    validate_move,
)
from app.placement import (
    FindSetsApply,
    PlacementSave,
    apply_find_sets,
    approved_selection,
    find_sets_request,
    save_new_student,
    search,
)
from app.rules.base import Report
from app.selection_store import (
    AlreadyDecided,
    NotApprovable,
    NotSaveable,
    approve_selection,
    choices_from_enrolments,
    save_selection,
    search_students,
    selection_options,
)
from app.selections import SelectionRequest
from app.settings import settings
from app.state import UnknownRecord, get_state
from app.timetable import BadChange, ChangeRequest, options, save, validate, view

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
    llm: bool  # day 13: a Gemini key is set, so the screens show the LLM controls


@app.get("/health")
def health(db_status: Annotated[DbStatus, Depends(check_db)]) -> Health:
    return Health(
        status="ok",
        db="ok" if db_status.reachable else "down",
        snapshot_version=db_status.snapshot_version,
        llm=llm.available(),
    )


@app.exception_handler(UnknownUser)
def unknown_user(_: Request, exc: UnknownUser) -> JSONResponse:
    return JSONResponse(status_code=401, content={"detail": str(exc)})


@app.exception_handler(UnknownRecord)
def unknown_record(_: Request, exc: UnknownRecord) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(NotApprovable)
def not_approvable(_: Request, exc: NotApprovable) -> JSONResponse:
    return JSONResponse(
        status_code=409, content={"detail": str(exc), "report": exc.report.model_dump()}
    )


@app.exception_handler(StaleSnapshot)
def stale_snapshot(_: Request, exc: StaleSnapshot) -> JSONResponse:
    return JSONResponse(
        status_code=409, content={"detail": str(exc), "report": exc.report.model_dump()}
    )


@app.exception_handler(AlreadyDecided)
def already_decided(_: Request, exc: AlreadyDecided) -> JSONResponse:
    return JSONResponse(status_code=409, content={"detail": str(exc)})


@app.exception_handler(NotSaveable)
def not_saveable(_: Request, exc: NotSaveable) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": str(exc)})


@app.exception_handler(BadMove)
def bad_move(_: Request, exc: BadMove) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": str(exc)})


@app.exception_handler(llm.LLMUnavailable)
def llm_unavailable(_: Request, exc: llm.LLMUnavailable) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": str(exc)})


@app.exception_handler(ParseFailed)
def parse_failed(_: Request, exc: ParseFailed) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.exception_handler(BadChange)
def bad_change(_: Request, exc: BadChange) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": str(exc)})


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
def demo_users(_: Annotated[str | None, Depends(signed_in_email)]) -> list[UserOut]:
    """Users for the role switcher. With sign-in on, only signed-in people see the list."""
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


@app.get("/students")
def students(q: str, user: Annotated[DemoUser, Depends(current_user)]) -> list[dict]:
    """Search students in the grades this user covers, by ID or name."""
    return search_students(get_state(), user, q)


@app.get("/students/{student_id}/selection")
def student_selection(student_id: str, user: Annotated[DemoUser, Depends(current_user)]) -> dict:
    """The student's current choices, worked out from their enrolments (the form's pre-fill)."""
    state = get_state()
    student = state.students.get(student_id)
    if student is None:
        raise UnknownRecord(f"Unknown student: {student_id}")
    user.require_grade(student.grade)
    current = choices_from_enrolments(state, CONFIG, student.id)
    approved = approved_selection(student.id)
    return {
        "student_id": student.id,
        "programme": student.programme,
        "choices": current,
        # Find sets is offered when the approved choices differ from the student's sets.
        "approved": approved,
        "differs": approved is not None and _same(approved["choices"]) != _same(current),
        "record": {
            "id": student.id,
            "name": student.name,
            "grade": student.grade,
            "residency": student.residency,
            "mtl_status": student.mtl_status,
            "home_language": student.home_language,
            "tutor_group": student.tutor_group,
            "band": student.band,
        },
    }


@app.get("/selections/options/{programme}")
def selections_options(programme: str, _: Annotated[DemoUser, Depends(current_user)]) -> dict:
    return selection_options(get_state(), CONFIG, programme)


@app.post("/selections", status_code=201)
def selections_save(
    request: SelectionRequest, user: Annotated[DemoUser, Depends(current_user)]
) -> dict:
    """Save a subject-selection request with its report. Existing students only."""
    return save_selection(get_state(), CONFIG, user, request)


@app.post("/selections/{request_id}/approve")
def selections_approve(
    request_id: str,
    user: Annotated[DemoUser, Depends(current_user)],
    reasons: Annotated[dict[str, str], Body(embed=True)] = {},  # noqa: B006
) -> dict:
    """Re-check against the latest snapshot, then approve. Soft rules need a reason each."""
    report = approve_selection(CONFIG, user, request_id, reasons)
    return {"id": request_id, "status": "approved", "report": report}


# ---------------------------------------------------------------- set moves (day 8)


def _student_in_scope(student_id: str, user: DemoUser):
    state = get_state()
    student = state.students.get(student_id)
    if student is None:
        raise UnknownRecord(f"Unknown student: {student_id}")
    user.require_grade(student.grade)
    return state


@app.post("/students/{student_id}/move/validate")
def move_validate(
    student_id: str, request: MoveRequest, user: Annotated[DemoUser, Depends(current_user)]
) -> dict:
    """Check moving a student from one set to another. Saves nothing."""
    state = _student_in_scope(student_id, user)
    return validate_move(state, CONFIG, student_id, request)


@app.post("/students/{student_id}/move", status_code=201)
def move_submit(
    student_id: str, request: MoveRequest, user: Annotated[DemoUser, Depends(current_user)]
) -> dict:
    """Save a set-move request with its report, for the timetabler to approve."""
    return save_move(get_state(), CONFIG, user, student_id, request)


@app.get("/sets")
def sets(
    _: Annotated[DemoUser, Depends(current_user)],
    grade: int | None = None,
    course: str | None = None,
    block: str | None = None,
) -> list[dict]:
    """The seat board: filled and capacity for each set. Seat counts only, no students."""
    return list_sets(get_state(), CONFIG, grade, course, block)


@app.get("/timetable/options")
def timetable_options(_: Annotated[DemoUser, Depends(current_user)]) -> dict:
    """Rooms, teacher codes and teaching periods for the request form's pickers."""
    return options(get_state())


@app.get("/timetable/{kind}/{key}")
def timetable(kind: str, key: str, user: Annotated[DemoUser, Depends(current_user)]) -> dict:
    """A teacher's, room's, set's or student's lessons, scoped by role. A student's timetable
    is derived from enrolments, sets and lessons, never stored."""
    state = get_state()
    found = view(state, user, kind, key, approval.pending_lessons())
    if kind == "student":  # keeps the day 8 shape: student_id, sets
        found |= {k: v for k, v in student_timetable(state, key).items() if k != "lessons"}
    return found


def _same(choices: dict) -> dict:
    """Choices compared without regard to the order of multi-pick slots."""
    return {k: sorted(v) if isinstance(v, list) else v for k, v in choices.items()}


# ---------------------------------------------------------------- placement (day 9)


@app.post("/placement/search")
def placement_search(
    request: SelectionRequest, user: Annotated[DemoUser, Depends(current_user)]
) -> dict:
    """Ranked clash-free set combinations for a new student. Saves nothing."""
    return search(get_state(), CONFIG, user, request)


@app.post("/placement", status_code=201)
def placement_save(body: PlacementSave, user: Annotated[DemoUser, Depends(current_user)]) -> dict:
    """Save the chosen combination as a new_student request, re-checked first."""
    return save_new_student(get_state(), CONFIG, user, body)


@app.post("/students/{student_id}/find-sets")
def find_sets(student_id: str, user: Annotated[DemoUser, Depends(current_user)]) -> dict:
    """Placement for an existing student's approved selection: only changed courses move."""
    state = _student_in_scope(student_id, user)
    return search(state, CONFIG, user, find_sets_request(state, CONFIG, student_id))


@app.post("/students/{student_id}/find-sets/apply", status_code=201)
def find_sets_apply(
    student_id: str, body: FindSetsApply, user: Annotated[DemoUser, Depends(current_user)]
) -> dict:
    """Turn a chosen combination into set_move requests for the timetabler."""
    return apply_find_sets(get_state(), CONFIG, user, student_id, body.sets)


# ---------------------------------------------------------------- timetable changes (day 10)


@app.post("/requests/validate")
def requests_validate(
    request: ChangeRequest, user: Annotated[DemoUser, Depends(current_user)]
) -> Report:
    """Check one or several timetable changes together on a trial copy. Saves nothing.
    Teachers may change only their own lessons; the timetabler any lesson."""
    return validate(get_state(), CONFIG, user, request)


@app.post("/requests", status_code=201)
def requests_save(request: ChangeRequest, user: Annotated[DemoUser, Depends(current_user)]) -> dict:
    """Re-check one timetable change and save it, with its report and snapshot version."""
    return save(get_state(), CONFIG, user, request)


# ---------------------------------------------------------------- approvals (day 12)


@app.get("/requests")
def requests_queue(
    user: Annotated[DemoUser, Depends(current_user)],
    type: str | None = None,
    status: str | None = None,
) -> list[dict]:
    """The approval queue in the user's scope; stale requests are re-checked."""
    return approval.queue(CONFIG, user, type, status)


class BatchCheck(BaseModel):
    ids: list[str]


@app.post("/requests/batch/validate")
def requests_batch(body: BatchCheck, user: Annotated[DemoUser, Depends(current_user)]) -> dict:
    """Apply the requests in order to one trial copy: BATCH_CONFLICT names both requests."""
    return approval.batch_validate(CONFIG, user, body.ids)


class Decision(BaseModel):
    seen_version: int | None = None  # the snapshot version the approver's report came from
    seen_status: str | None = None


class OverrideDecision(Decision):
    reasons: dict[str, str]  # one per soft rule


class RejectDecision(BaseModel):
    reason: str


@app.post("/requests/{request_id}/approve")
def request_approve(
    request_id: str, user: Annotated[DemoUser, Depends(current_user)], body: Decision | None = None
) -> dict:
    """Green only: re-checks against the latest snapshot and applies in one transaction."""
    body = body or Decision()
    return approval.approve(CONFIG, user, request_id, None, body.seen_version, body.seen_status)


@app.post("/requests/{request_id}/override")
def request_override(
    request_id: str, body: OverrideDecision, user: Annotated[DemoUser, Depends(current_user)]
) -> dict:
    """Amber: needs a reason for each soft rule."""
    return approval.approve(
        CONFIG, user, request_id, body.reasons, body.seen_version, body.seen_status
    )


@app.post("/requests/{request_id}/reject")
def request_reject(
    request_id: str, body: RejectDecision, user: Annotated[DemoUser, Depends(current_user)]
) -> dict:
    return approval.reject(user, request_id, body.reason)


def _timetabler_only(user: DemoUser) -> None:
    # The change list holds every grade's student moves.
    if user.role != "timetabler":
        raise OutOfScope(f"{user.username} can't read the change list")


# ---------------------------------------------------------------- demo controls (day 14)


@app.post("/demo/reset")
def demo_reset(user: Annotated[DemoUser, Depends(current_user)]) -> dict:
    """Reload the demo school, clear every request and reset the snapshot to v1."""
    return demo.reset(user)


@app.post("/demo/scenario/{n}")
def demo_scenario(n: int, user: Annotated[DemoUser, Depends(current_user)]) -> dict:
    """Set up demo scenario n and say who to act as, which screen to open and what to do."""
    return demo.scenario(CONFIG, user, n)


@app.get("/changes")
def changes(user: Annotated[DemoUser, Depends(current_user)], pending: bool = False) -> list[dict]:
    """The change list for iSAMS, in the order to apply it."""
    _timetabler_only(user)
    return approval.change_list(pending)


@app.post("/changes/{change_id}/applied")
def change_applied(change_id: int, user: Annotated[DemoUser, Depends(current_user)]) -> dict:
    return approval.mark_applied(user, change_id)


@app.get("/export/changes.csv")
def export_changes(user: Annotated[DemoUser, Depends(current_user)]) -> Response:
    """The pending change list as CSV (a stub format)."""
    _timetabler_only(user)
    import csv
    import io

    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(approval.CSV_COLUMNS)
    writer.writerows(approval.export_rows())
    return Response(
        out.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=changes.csv"},
    )


# ---------------------------------------------------------------- day 13: LLM


class ParseText(BaseModel):
    text: str = Field(min_length=1, max_length=500)


@app.post("/llm/parse")
def llm_parse(
    body: ParseText,
    user: Annotated[DemoUser, Depends(current_user)],
    provider: Annotated[llm.LLMProvider, Depends(llm.get_provider)],
) -> dict:
    """A plain-English request as one structured change, or a clarifying question. The
    change fills the form; the user checks and submits it as usual."""
    return parse(get_state(), CONFIG, user, body.text, provider)


class ExplainBody(BaseModel):
    report: Report


@app.post("/llm/explain")
def llm_explain(
    body: ExplainBody,
    _: Annotated[DemoUser, Depends(current_user)],
    provider: Annotated[llm.LLMProvider, Depends(llm.get_provider)],
) -> dict:
    """A report in plain English. Code discards a reply that names records outside it."""
    return explain(get_state(), body.report, provider)
