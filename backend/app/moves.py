"""Day 8: student set moves, the seat board and a student's timetable.

Submitting a move saves a `set_move` request. Approving it, which changes enrolments and the
snapshot version, is the approval queue's job (day 12).
"""

from psycopg.types.json import Jsonb
from pydantic import BaseModel

from app.auth import DemoUser
from app.config import Config
from app.db import connect
from app.engine import run, validate_selection
from app.rules.base import Report, Suggestion
from app.rules.moves import Move, clashes, min_size, seat_available
from app.selection_store import choices_from_enrolments
from app.selections import SelectionRequest
from app.state import Change, Lesson, SchoolSet, State, UnknownRecord

DAYS = {"MON": "Mon", "TUE": "Tue", "WED": "Wed", "THU": "Thu", "FRI": "Fri"}


class MoveRequest(BaseModel):
    from_set: str
    to_set: str


class BadMove(Exception):
    """The move doesn't make sense: the student isn't in the source set, etc. (HTTP 400)."""


def _set(state: State, code: str) -> SchoolSet:
    found = state.sets.get(code)
    if found is None:
        raise UnknownRecord(f"Unknown set: {code}")
    return found


def resolve_move(state: State, cfg: Config, sid: str, req: MoveRequest) -> Move:
    student = state.students.get(sid)
    if student is None:
        raise UnknownRecord(f"Unknown student: {sid}")
    source, target = _set(state, req.from_set), _set(state, req.to_set)
    mine = state.sets_of_student(sid)
    if source.code not in mine:
        raise BadMove(f"{sid} isn't in {source.code}")
    if target.code in mine:
        raise BadMove(f"{sid} is already in {target.code}")
    if target.grade != student.grade:
        raise BadMove(
            f"{target.code} is a grade {target.grade} set; {sid} is in grade {student.grade}"
        )
    after = state.apply(Change(add=((sid, target.code),), remove=((sid, source.code),)))
    selection = None
    if source.course != target.course:
        choices = choices_from_enrolments(after, cfg, sid)
        request = SelectionRequest(student_id=sid, programme=student.programme, choices=choices)
        selection = validate_selection(after, cfg, request)
    return Move(student, source, target, state, after, cfg, selection)


def _suggestions(m: Move) -> list[Suggestion]:
    """Parallel sets with a seat that fit the student's timetable, emptiest first."""
    found = []
    for p in m.before.parallel_sets(m.target):
        if p.code in (m.target.code, m.source.code):
            continue
        change = Change(add=((m.student.id, p.code),), remove=((m.student.id, m.source.code),))
        alt = Move(m.student, m.source, p, m.before, m.before.apply(change), m.cfg)
        if seat_available(alt) or clashes(alt):
            continue
        seats = p.capacity - m.before.size(p.code)
        found.append((m.before.size(p.code), p.code, seats))
    return [
        Suggestion(
            kind="parallel_set",
            detail=f"{code} has {seats} seat{'s' if seats != 1 else ''} and fits"
            f" {m.student.id}'s timetable.",
            entities=[m.student.id, code],
        )
        for _, code, seats in sorted(found)
    ]


def validate_move(state: State, cfg: Config, sid: str, req: MoveRequest) -> dict:
    m = resolve_move(state, cfg, sid, req)
    report = run("move", m, cfg, state.version)
    if {"SEAT_AVAILABLE", "MOVE_NO_CLASH"} & {v.rule for v in report.violations}:
        report.suggestions = _suggestions(m)
    shown = {m.source.code: m.source, m.target.code: m.target}
    for s in (m.source, m.target):
        shown |= {p.code: p for p in state.parallel_sets(s)}
    sets = [
        {
            "code": s.code,
            "course": s.course,
            "before": state.size(s.code),
            "after": m.after.size(s.code),
            "capacity": s.capacity,
            "min_size": min_size(s, cfg),
        }
        for s in sorted(shown.values(), key=lambda s: (s.course, s.code))
    ]
    return {"report": report, "sets": sets}


def save_move(state: State, cfg: Config, user: DemoUser, sid: str, req: MoveRequest) -> dict:
    student = state.students.get(sid)
    if student is None:
        raise UnknownRecord(f"Unknown student: {sid}")
    user.require_grade(student.grade)
    report: Report = validate_move(state, cfg, sid, req)["report"]
    payload = {"student_id": sid} | req.model_dump()
    with connect() as conn:
        row = conn.execute(
            "insert into change_requests (type, payload, requested_by, status,"
            " validation_report, snapshot_version)"
            " values ('set_move', %s, %s, 'submitted', %s, %s) returning id",
            (Jsonb(payload), user.username, Jsonb(report.model_dump()), report.snapshot_version),
        ).fetchone()
    assert row
    return {"id": row[0], "report": report}


# ---------------------------------------------------------------- reading


def list_sets(
    state: State, cfg: Config, grade: int | None, course: str | None, block: str | None
) -> list[dict]:
    """The seat board: every set's filled and capacity counts. No student data."""
    limit = cfg.rules.thresholds.set_balance_max_difference
    rows = []
    for s in sorted(state.sets.values(), key=lambda s: (s.grade, s.course, s.code)):
        if s.course == "REG" or (grade and s.grade != grade):
            continue
        if (course and s.course != course) or (block and s.block != block):
            continue
        sizes = [state.size(p.code) for p in state.balance_group(s)]
        rows.append(
            {
                "code": s.code,
                "course": s.course,
                "course_name": state.courses[s.course].name,
                "grade": s.grade,
                "block": s.block,
                "teacher": s.teacher,
                "room": s.room,
                "size": state.size(s.code),
                "capacity": s.capacity,
                "min_size": min_size(s, cfg),
                "below_min": state.taught_size(s.code) < min_size(s, cfg),
                "unbalanced": len(sizes) > 1 and max(sizes) - min(sizes) > limit,
                "shares_with": state.partner.get(s.code),
            }
        )
    return rows


def _period(pid: str) -> tuple[str, str, int]:
    week, day, slot = pid.split("-")
    return week, DAYS[day], 0 if slot == "TG" else int(slot.removeprefix("P"))


def student_timetable(state: State, sid: str) -> dict:
    """Derived from enrolments, sets and lessons: never stored (AGENTS.md)."""
    if sid not in state.students:
        raise UnknownRecord(f"Unknown student: {sid}")
    mine = set(state.sets_of_student(sid))
    return {"student_id": sid, "sets": sorted(mine), "lessons": lessons_of(state, mine)}


def lessons_of(state: State, mine: set[str]) -> list[dict]:
    """The lessons of some sets, in timetable order: a timetable or a placement preview."""
    return lesson_rows(state, [x for x in state.lessons if x.set_code in mine])


def lesson_rows(
    state: State, chosen: list[Lesson], pending: set[tuple[str, str]] | None = None
) -> list[dict]:
    """Lessons as timetable grid rows, in timetable order. `pending`: (set, period) of
    lessons with approved changes not yet entered in iSAMS."""
    lessons = []
    for lesson in chosen:
        week, day, period = _period(lesson.period)
        s = state.sets[lesson.set_code]
        lessons.append(
            {
                "period_id": lesson.period,
                "week": week,
                "day": day,
                "period": period,
                "set": s.code,
                "course": s.course,
                "course_name": state.courses[s.course].name,
                "teacher": lesson.teacher,
                "room": lesson.room,
                "pending": (lesson.set_code, lesson.period) in (pending or ()),
            }
        )
    order = list(DAYS.values())
    lessons.sort(key=lambda x: (str(x["week"]), order.index(str(x["day"])), int(x["period"])))
    return lessons
