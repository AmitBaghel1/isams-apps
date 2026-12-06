"""Timetable changes (room change, lesson move, lesson swap, reassign) and the viewer.

Day 10: `POST /requests/validate` saves nothing. The changes in one request are applied in
order to one trial copy and checked together. Day 11: the timetable viewer, and
`POST /requests`, which re-checks and saves one change. Approving it is day 12.
"""

from dataclasses import replace
from typing import Annotated, Literal

from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from app.auth import DemoUser, OutOfScope
from app.config import Config
from app.db import connect
from app.engine import run
from app.moves import lesson_rows
from app.rules.base import Report, Suggestion
from app.rules.timetable import Edit, Trial
from app.state import Change, Lesson, State, UnknownRecord

MAX_SUGGESTIONS = 3


class LessonRef(BaseModel):
    set: str
    period: str


class RoomChange(LessonRef):
    type: Literal["room_change"]
    room: str


class LessonMove(LessonRef):
    type: Literal["lesson_move"]
    to_period: str
    room: str | None = None  # optional: move into a different room too (day 11)


class LessonSwap(BaseModel):
    type: Literal["lesson_swap"]
    a: LessonRef
    b: LessonRef


class Reassign(LessonRef):
    type: Literal["reassign"]
    teacher: str


TimetableChange = Annotated[
    RoomChange | LessonMove | LessonSwap | Reassign, Field(discriminator="type")
]


class ChangeRequest(BaseModel):
    changes: list[TimetableChange] = Field(min_length=1)


class BadChange(Exception):
    """The change doesn't make sense, e.g. a move into a registration period (HTTP 400)."""


def _lessons(state: State, user: DemoUser, ref: LessonRef) -> list[Lesson]:
    """The lesson, plus its joint partner's lesson at the same period: they move together."""
    if ref.set not in state.sets:
        raise UnknownRecord(f"Unknown set: {ref.set}")
    lesson = state.lesson(ref.set, ref.period)
    if state.sets[ref.set].course == "REG":
        raise BadChange("Registration periods aren't changed through timetable requests")
    user.require_teacher(lesson.teacher)
    partner = state.partner.get(ref.set)
    found = [lesson]
    if partner:
        found += [x for x in state.lessons_at(ref.period) if x.set_code == partner]
    return found


def _period(state: State, period: str) -> str:
    if period not in state.lesson_periods:
        raise BadChange(f"{period} isn't a teaching period")
    return period


def _edit(state: State, user: DemoUser, c) -> Edit:
    if isinstance(c, LessonSwap):
        # The two lessons trade slots: each takes the other's period and room.
        a, b = _lessons(state, user, c.a), _lessons(state, user, c.b)
        pairs = [(x, replace(x, period=b[0].period, room=b[0].room)) for x in a]
        pairs += [(x, replace(x, period=a[0].period, room=a[0].room)) for x in b]
        return _changed(Edit(c.type, tuple(pairs)))
    lessons = _lessons(state, user, c)
    if isinstance(c, RoomChange | LessonMove) and c.room and c.room not in state.rooms:
        raise UnknownRecord(f"Unknown room: {c.room}")
    if isinstance(c, RoomChange):
        new = {"room": c.room}
    elif isinstance(c, LessonMove):
        new = {"period": _period(state, c.to_period)} | ({"room": c.room} if c.room else {})
    else:
        if c.teacher not in state.teachers:
            raise UnknownRecord(f"Unknown teacher: {c.teacher}")
        new = {"teacher": c.teacher}
    return _changed(Edit(c.type, tuple((x, replace(x, **new)) for x in lessons)))


def _changed(edit: Edit) -> Edit:
    """Refuse a change that leaves the timetable as it is, such as swapping two lessons of
    one set (each takes the other's period and room) or moving a lesson to its own room."""
    if {old for old, _ in edit.lessons} == {new for _, new in edit.lessons}:
        raise BadChange("This change leaves the timetable as it is")
    return edit


def resolve(state: State, cfg: Config, user: DemoUser, request: ChangeRequest) -> Trial:
    """Apply the changes in order to a trial copy. The real snapshot is untouched."""
    current, edits = state, []
    origin: dict[Lesson, Lesson] = {}  # lesson now -> lesson in the snapshot
    for c in request.changes:
        edit = _edit(current, user, c)
        edits.append(edit)
        for old, new in edit.lessons:
            origin[new] = origin.pop(old, old)
        current = current.apply(Change(lessons=edit.lessons))
    moved = tuple(sorted(((o, n) for n, o in origin.items() if n != o), key=lambda p: p[1].period))
    return Trial(state, current, tuple(edits), moved, cfg)


ROOM_RULES = {"ROOM_FREE", "ROOM_CAPACITY", "ROOM_TYPE"}


def _check(state: State, cfg: Config, user: DemoUser, *changes) -> Report:
    request = ChangeRequest(changes=list(changes))
    return run("timetable", resolve(state, cfg, user, request), cfg, state.version)


def _free_rooms(state: State, cfg: Config, code: str, period: str) -> list:
    """Rooms of the right type, big enough and unbooked at the period: same building first.
    A quick filter; every suggestion is still checked by the engine."""
    s = state.sets[code]
    home = state.rooms.get(s.room or "")
    category = state.courses[s.course].category
    allowed = cfg.rules.thresholds.specialist_rooms.get(category) or ([home.type] if home else [])
    booked = {x.room for x in state.lessons_at(period)}
    size = state.taught_size(code)
    rooms = [
        r
        for r in state.rooms.values()
        if r.type in allowed and r.capacity >= size and r.code not in booked
    ]
    return sorted(rooms, key=lambda r: (home is None or r.block != home.block, r.code))


def _room_suggestions(state: State, cfg: Config, user: DemoUser, c: RoomChange) -> list:
    found = []
    for r in _free_rooms(state, cfg, c.set, c.period):
        if _check(state, cfg, user, c.model_copy(update={"room": r.code})).status == "pass":
            found.append(
                Suggestion(
                    kind="free_room",
                    detail=f"{r.code} ({r.type}, seats {r.capacity}) is free at {c.period}.",
                    entities=[r.code, c.set, c.period],
                )
            )
            if len(found) == MAX_SUGGESTIONS:
                break
    return found


def _period_suggestions(state: State, cfg: Config, user: DemoUser, c: LessonMove) -> list:
    """Teaching periods where the teacher and the whole set are free; with a free room
    when the lesson's own room is booked then."""
    found = []
    taken = state.periods_of_set(c.set)
    for p in state.lesson_periods:
        if p == c.to_period or p in taken:
            continue
        move = c.model_copy(update={"to_period": p})
        report = _check(state, cfg, user, move)
        room = None
        if report.status != "pass" and {v.rule for v in report.violations} <= ROOM_RULES:
            for r in _free_rooms(state, cfg, c.set, p):
                in_room = RoomChange(type="room_change", set=c.set, period=p, room=r.code)
                if _check(state, cfg, user, move, in_room).status == "pass":
                    room = r.code
                    break
        if report.status == "pass" or room:
            where = f" in {room}" if room else ""
            found.append(
                Suggestion(
                    kind="free_period",
                    detail=f"{p}{where}: the teacher and every student in {c.set} are free.",
                    entities=[p, c.set, *([room] if room else [])],
                )
            )
            if len(found) == MAX_SUGGESTIONS:
                break
    return found


def validate(state: State, cfg: Config, user: DemoUser, request: ChangeRequest) -> Report:
    report = _check(state, cfg, user, *request.changes)
    failed = {v.rule for v in report.violations}
    # shortcut: suggestions only for a single change; a batch gets its report alone.
    if len(request.changes) == 1:
        c = request.changes[0]
        if isinstance(c, RoomChange) and failed & ROOM_RULES:
            report.suggestions = _room_suggestions(state, cfg, user, c)
        elif isinstance(c, LessonMove) and failed & {"STUDENTS_FREE", "TEACHER_FREE"}:
            report.suggestions = _period_suggestions(state, cfg, user, c)
    return report


# ---------------------------------------------------------------- viewer and saving (day 11)

STORED_TYPE = {"reassign": "teacher_reassign"}  # change_requests.type names it so


def view(
    state: State, user: DemoUser, kind: str, key: str, pending: set[tuple[str, str]] | None = None
) -> dict:
    """A teacher's, room's, set's or student's lessons, within the user's scope.

    `pending` marks lessons with approved changes not yet entered in iSAMS (day 12).
    Teachers: their own timetable and the sets they teach. Coordinators: students and sets
    in their grades, and any teacher or room. The timetabler: everything.
    """
    teacher = user.role == "teacher"
    if kind == "teacher":
        if key not in state.teachers:
            raise UnknownRecord(f"Unknown teacher: {key}")
        if teacher:
            user.require_teacher(key)
        chosen = [x for x in state.lessons if x.teacher == key]
    elif kind == "room":
        if key not in state.rooms:
            raise UnknownRecord(f"Unknown room: {key}")
        if teacher:
            raise OutOfScope(f"{user.username} can't view room timetables")
        chosen = [x for x in state.lessons if x.room == key]
    elif kind == "set":
        s = state.sets.get(key)
        if s is None:
            raise UnknownRecord(f"Unknown set: {key}")
        chosen = [x for x in state.lessons if x.set_code == key]
        if teacher:
            if not any(x.teacher == user.teacher_code for x in chosen):
                raise OutOfScope(f"{user.username} doesn't teach {key}")
        else:
            user.require_grade(s.grade)
    elif kind == "student":
        student = state.students.get(key)
        if student is None:
            raise UnknownRecord(f"Unknown student: {key}")
        if teacher:
            raise OutOfScope(f"{user.username} can't view student timetables")
        user.require_grade(student.grade)
        mine = set(state.sets_of_student(key))
        chosen = [x for x in state.lessons if x.set_code in mine]
    else:
        raise UnknownRecord(f"Unknown timetable kind: {kind}")
    return {"kind": kind, "id": key, "lessons": lesson_rows(state, chosen, pending)}


# The importer puts lessons that have no room (e.g. PE outdoors) in this placeholder room.
NO_ROOM = "NOROOM"


def options(state: State) -> dict:
    """What the request form can pick: rooms, teachers (codes only) and teaching periods."""
    return {
        "rooms": [
            {"code": r.code, "type": r.type, "capacity": r.capacity, "block": r.block}
            for r in sorted(state.rooms.values(), key=lambda r: r.code)
            if r.code != NO_ROOM
        ],
        "teachers": sorted(state.teachers),
        "periods": list(state.lesson_periods),
    }


def save(state: State, cfg: Config, user: DemoUser, request: ChangeRequest) -> dict:
    """Re-check one change on the server and save it as a submitted request."""
    if len(request.changes) != 1:
        raise BadChange("A request holds one change; check several together in the queue")
    report = validate(state, cfg, user, request)
    kind = request.changes[0].type
    with connect() as conn:
        row = conn.execute(
            "insert into change_requests (type, payload, requested_by, status,"
            " validation_report, snapshot_version)"
            " values (%s, %s, %s, 'submitted', %s, %s) returning id",
            (
                STORED_TYPE.get(kind, kind),
                Jsonb(request.model_dump(exclude_none=True)),
                user.username,
                Jsonb(report.model_dump()),
                report.snapshot_version,
            ),
        ).fetchone()
    assert row
    return {"id": row[0], "report": report}
