"""Day 9: find clash-free set combinations for a new student, or for an existing student's
approved selection (Find sets).

Decisions of 3 Dec 2026:
- Home languages go into existing school sets only (D5): no external tutors are booked.
- A new student joins a form as a unit (its registration set plus the class sets the whole
  form shares, e.g. 9REG-1 with 9MAT-1); in G7-8 they also join a band as a unit.
- Required courses are the ones chosen; a course with no set this year has no placement.
"""

from collections import defaultdict

from psycopg.types.json import Jsonb
from pydantic import BaseModel

from app.auth import DemoUser
from app.config import Config
from app.db import connect
from app.engine import run, validate_selection
from app.moves import BadMove, MoveRequest, lessons_of, validate_move
from app.rules.base import Report
from app.rules.placement import Placement
from app.selection_store import choices_from_enrolments
from app.selections import SelectionRequest
from app.state import Change, SchoolSet, State, UnknownRecord

UNIT_SHARE = 0.9  # a class set belongs to a form or band when 90% of its members take it
MAX_RESULTS = 500  # shortcut: complete combinations ranked; raise it if the top 10 look thin
TOP = 10


class PlacementSave(BaseModel):
    request: SelectionRequest
    sets: list[str]


class FindSetsApply(BaseModel):
    sets: list[str]


def required_courses(state: State, cfg: Config, request: SelectionRequest) -> set[str]:
    """Every course the student takes: the fixed ones, the chosen ones and registration."""
    prog = cfg.curriculum.programmes[request.programme]
    names = {c.name for c in prog.components if not c.options}
    if request.eal and prog.eal:
        names = (names - set(prog.eal.replaces)) | {"EAL"}
    # Owner, 6 Dec 2026: an unexamined core course with no sets anywhere (the real school's
    # IB PE and study periods) isn't timetabled; its periods are free.
    untimetabled = {c.name for c in prog.components if not c.options and not c.examined}
    mine = (c for c in state.courses.values() if request.programme in c.programme_codes)
    fixed = {
        c.code
        for c in mine
        if c.name in names and (c.name not in untimetabled or state.sets_of_course(c.code))
    }
    return fixed | set(request.chosen_codes()) | {"REG"}


def _units(state: State, grade: int, required: set[str], dropped: set[str]) -> list[list[tuple]]:
    """Choice points of sets that go together: one form (and in G7-8 one band) each."""
    groups: dict[str, list[str]] = {}
    for s in state.sets.values():
        if s.grade == grade and s.course == "REG":
            groups[f"form {s.code}"] = state.students_of_set(s.code)
    bands: dict[str, list[str]] = defaultdict(list)
    for st in state.students.values():
        if st.grade == grade and st.band:
            bands[st.band].append(st.id)
    groups |= {f"band {b}": ids for b, ids in bands.items()}

    class_sets = [
        s for s in state.sets.values() if s.grade == grade and s.block is None and s.course != "REG"
    ]
    forms, banded = [], []
    for name, members in sorted(groups.items()):
        if not members:
            continue
        unit = [s for s in class_sets if _share(state, s, members) >= UNIT_SHARE]
        if name.startswith("form "):
            unit.append(state.sets[name.removeprefix("form ")])
        courses = {s.course for s in unit}
        if courses - required - dropped:
            continue  # e.g. an FC form for an IGCSE student
        keep = tuple(s.code for s in unit if s.course in required)
        (forms if name.startswith("form ") else banded).append(keep)
    return [forms] + ([banded] if banded else [])


def _share(state: State, s: SchoolSet, members: list[str]) -> float:
    return len(set(state.students_of_set(s.code)) & set(members)) / len(members)


def _timings(state: State, grade: int, course: str, skip: set[str]) -> list[str]:
    """One set per distinct timing: parallel sets in a block meet together, so only the
    emptiest one with a seat is worth trying."""
    best: dict[frozenset[str], SchoolSet] = {}
    for s in state.sets_of_course(course):
        if s.grade != grade or s.code in skip or state.size(s.code) >= s.capacity:
            continue
        key = state.periods_of_set(s.code)
        if key not in best or state.size(s.code) < state.size(best[key].code):
            best[key] = s
    return sorted(
        (s.code for s in best.values()), key=lambda c: state.size(c) / state.sets[c].capacity
    )


def _search(state: State, grade: int, start: tuple[str, ...], choice_points, courses) -> list:
    """Depth-first: choose units, then one set per remaining course, pruning on seats and
    clashes. Returns up to MAX_RESULTS complete combinations."""
    found: list[tuple[str, ...]] = []

    def free(codes, busy) -> bool:
        periods = [state.busy_periods(c) for c in codes]
        if any(state.size(c) >= state.sets[c].capacity for c in codes if c not in start):
            return False
        seen: set[str] = set(busy)
        for p in periods:
            if seen & p:
                return False
            seen |= p
        return True

    def busy_of(codes):
        return frozenset().union(*(state.busy_periods(c) for c in codes))

    def pick_courses(chosen, busy, todo):
        if len(found) >= MAX_RESULTS:
            return
        if not todo:
            found.append(chosen)
            return
        course, rest = todo[0], todo[1:]
        for code in _timings(state, grade, course, set(chosen)):
            p = state.busy_periods(code)
            if not busy & p:
                pick_courses((*chosen, code), busy | p, rest)

    def pick_units(chosen, busy, points):
        if len(found) >= MAX_RESULTS:
            return
        if not points:
            covered = {state.sets[c].course for c in chosen}
            todo = [c for c in courses if c not in covered]
            # Most constrained first: fewest timings to choose from.
            todo.sort(key=lambda c: len(_timings(state, grade, c, set(chosen))))
            pick_courses(chosen, busy, todo)
            return
        for unit in points[0]:
            new = [c for c in unit if c not in chosen]
            if free(new, busy):
                pick_units((*chosen, *new), busy | busy_of(new), points[1:])

    pick_units(start, busy_of(start), choice_points)
    return found


def _report(state: State, cfg: Config, who: str, sets, joining, selection: Report) -> Report:
    placed = run(
        "placement", Placement(who, tuple(sets), frozenset(joining), state, cfg), cfg, state.version
    )
    return Report.of(selection.violations + placed.violations, state.version)


def search(state: State, cfg: Config, user: DemoUser, request: SelectionRequest) -> dict:
    """Ranked placements: fewest soft rules, then the emptiest sets. Top 10."""
    if request.student_id is not None:
        student = state.students.get(request.student_id)
        if student is None:
            raise UnknownRecord(f"Unknown student: {request.student_id}")
        grade, who = student.grade, student.id
    else:
        assert request.student
        grade, who = request.student.grade, "This student"
    user.require_grade(grade)
    if request.programme not in cfg.curriculum.programmes:
        raise UnknownRecord(f"Unknown programme: {request.programme}")

    selection = validate_selection(state, cfg, request)
    required = required_courses(state, cfg, request)
    out = {"report": selection, "required": sorted(required), "results": []}
    missing = sorted(
        c for c in required if not any(s.grade == grade for s in state.sets_of_course(c))
    )
    out["no_set"] = missing
    if selection.status == "fail" or missing:
        return out

    if request.student_id is not None:  # Find sets: keep the sets of courses still taken
        start = tuple(c for c in state.sets_of_student(who) if state.sets[c].course in required)
        points: list = []
    else:
        start = ()
        prog = cfg.curriculum.programmes[request.programme]
        dropped = set()
        if request.eal and prog.eal:
            dropped = {c.code for c in state.courses.values() if c.name in prog.eal.replaces}
        points = _units(state, grade, required, dropped)
    combos = _search(state, grade, start, points, sorted(required))

    ranked = []
    for sets in combos:
        joining = set(sets) - set(start)
        report = _report(state, cfg, who, sets, joining, selection)
        if report.status == "fail":
            continue
        soft = sum(v.severity == "soft" for v in report.violations)
        fill = sum((state.size(c) + 1) / state.sets[c].capacity for c in joining)
        ranked.append((soft, fill, sets, report))
    ranked.sort(key=lambda r: (r[0], r[1], r[2]))
    out["searched"] = len(combos)
    out["results"] = [
        {
            "rank": n,
            "sets": [
                {
                    "code": c,
                    "course": state.sets[c].course,
                    "course_name": state.courses[state.sets[c].course].name,
                    "size": state.size(c),
                    "capacity": state.sets[c].capacity,
                    "joining": c not in start,
                }
                for c in sorted(sets, key=lambda c: state.sets[c].course)
            ],
            "report": report,
            "lessons": lessons_of(state, set(sets)),
        }
        for n, (_, _, sets, report) in enumerate(ranked[:TOP], start=1)
    ]
    return out


# ---------------------------------------------------------------- saving


def _check_sets(state: State, cfg: Config, request: SelectionRequest, sets: list[str]) -> Report:
    """Re-validate one chosen combination: its courses, seats, clashes and balance."""
    for code in sets:
        if code not in state.sets:
            raise UnknownRecord(f"Unknown set: {code}")
    if {state.sets[c].course for c in sets} != required_courses(state, cfg, request):
        raise BadMove("These sets don't cover exactly the courses this selection needs")
    who = request.student_id or "This student"
    start = set(state.sets_of_student(request.student_id)) if request.student_id else set()
    return _report(
        state, cfg, who, sets, set(sets) - start, validate_selection(state, cfg, request)
    )


def save_new_student(state: State, cfg: Config, user: DemoUser, body: PlacementSave) -> dict:
    """Choosing a placement saves a new_student request for the timetabler to approve."""
    if body.request.student is None:
        raise BadMove("A placement for a new student needs the student's profile")
    user.require_grade(body.request.student.grade)
    report = _check_sets(state, cfg, body.request, body.sets)
    payload = body.request.model_dump() | {"sets": sorted(body.sets)}
    with connect() as conn:
        row = conn.execute(
            "insert into change_requests (type, payload, requested_by, status,"
            " validation_report, snapshot_version)"
            " values ('new_student', %s, %s, 'submitted', %s, %s) returning id",
            (Jsonb(payload), user.username, Jsonb(report.model_dump()), report.snapshot_version),
        ).fetchone()
    assert row
    return {"id": row[0], "report": report}


def approved_selection(sid: str) -> dict | None:
    with connect() as conn:
        row = conn.execute(
            "select programme_code, choices from student_selections where student_id = %s", (sid,)
        ).fetchone()
    return {"programme": row[0], "choices": row[1]} if row else None


def find_sets_request(state: State, cfg: Config, sid: str) -> SelectionRequest:
    approved = approved_selection(sid)
    if approved is None:
        raise BadMove(f"{sid} has no approved subject selection")
    return SelectionRequest(student_id=sid, **approved)


def apply_find_sets(state: State, cfg: Config, user: DemoUser, sid: str, sets: list[str]) -> dict:
    """One set_move request per changed course, each checked with the others applied."""
    student = state.students.get(sid)
    if student is None:
        raise UnknownRecord(f"Unknown student: {sid}")
    user.require_grade(student.grade)
    request = find_sets_request(state, cfg, sid)
    _check_sets(state, cfg, request, sets)
    current = set(state.sets_of_student(sid))
    removed, added = sorted(current - set(sets)), sorted(set(sets) - current)
    pairs = _pair(state, cfg, sid, request, removed, added)
    made = []
    for i, (src, dst) in enumerate(pairs):
        others = [(s, d) for j, (s, d) in enumerate(pairs) if j != i]
        base = state.apply(
            Change(
                add=tuple((sid, d) for _, d in others), remove=tuple((sid, s) for s, _ in others)
            )
        )
        move = MoveRequest(from_set=src, to_set=dst)
        report = validate_move(base, cfg, sid, move)["report"]
        payload = {"student_id": sid} | move.model_dump() | {"find_sets": True}
        with connect() as conn:
            row = conn.execute(
                "insert into change_requests (type, payload, requested_by, status,"
                " validation_report, snapshot_version)"
                " values ('set_move', %s, %s, 'submitted', %s, %s) returning id",
                (Jsonb(payload), user.username, Jsonb(report.model_dump()), state.version),
            ).fetchone()
        assert row
        made.append({"id": row[0], "from_set": src, "to_set": dst, "report": report})
    return {"requests": made}


def _pair(state, cfg, sid, request, removed, added) -> list[tuple[str, str]]:
    """Match each set left to the set joined in the same slot (e.g. Options, Group 3)."""
    if len(removed) != len(added):
        raise BadMove("Find sets pairs one set left with one set joined; these don't pair up")
    old = choices_from_enrolments(state, cfg, sid)
    new = request.choices

    def slot(choices, course):
        return next(
            (k for k, v in choices.items() if v == course or (isinstance(v, list) and course in v)),
            "",
        )

    pairs, left = [], list(added)
    for src in removed:
        key = slot(old, state.sets[src].course)
        dst = next((d for d in left if slot(new, state.sets[d].course) == key), left[0])
        left.remove(dst)
        pairs.append((src, dst))
    return pairs
