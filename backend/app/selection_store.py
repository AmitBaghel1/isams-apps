"""Day 7: what the subject-selection screen reads and writes.

Approving a selection records the choices only (decision of 2 Dec 2026): enrolments and the
snapshot version don't change, because the timetable hasn't. Moving the student into sets
comes later (Find sets, day 9).
"""

from collections import defaultdict

from psycopg.types.json import Jsonb

from app.auth import DemoUser, OutOfScope
from app.config import Config
from app.db import connect
from app.engine import validate_selection
from app.rules.base import Report
from app.rules.ib import IB_LEVELS
from app.rules.selection import LANGUAGE_SLOTS
from app.selections import SelectionRequest
from app.state import Course, State, UnknownRecord, get_state


class NotApprovable(Exception):
    """The selection fails its rules, or a soft rule has no override reason (HTTP 409)."""

    def __init__(self, message: str, report: Report):
        super().__init__(message)
        self.report = report


class AlreadyDecided(Exception):
    """The request was already approved or rejected (HTTP 409)."""


class NotSaveable(Exception):
    """Only existing students' selections are saved (HTTP 400)."""


# ---------------------------------------------------------------- reading


def search_students(state: State, user: DemoUser, q: str, limit: int = 20) -> list[dict]:
    if user.role == "teacher":
        raise OutOfScope(f"{user.username} can't search student records")
    q = q.strip().lower()
    found = []
    for s in sorted(state.students.values(), key=lambda s: s.id):
        if user.role != "timetabler" and s.grade not in user.grades:
            continue
        if q in s.id.lower() or (s.name and q in s.name.lower()):
            found.append(
                {
                    "id": s.id,
                    "name": s.name,
                    "grade": s.grade,
                    "programme": s.programme,
                    "tutor_group": s.tutor_group,
                    "band": s.band,
                }
            )
            if len(found) == limit:
                break
    return found


def choices_from_enrolments(state: State, cfg: Config, sid: str) -> dict:
    """An existing student's current choices, worked out from their sets (the pre-fill)."""
    s = state.students.get(sid)
    if s is None:
        raise UnknownRecord(f"Unknown student: {sid}")
    programme = cfg.curriculum.programmes[s.programme]
    fixed = {c.name for c in programme.components if not c.options}
    language_slot = next((c.name for c in programme.components if c.name in LANGUAGE_SLOTS), None)
    arts = next((c.options or [] for c in programme.components if c.name == "The Arts"), [])
    choices: dict = {}
    for code in state.sets_of_student(sid):
        course = state.courses[state.sets[code].course]
        if course.code == "REG" or course.name in fixed:
            continue
        if course.name == "EAL":
            choices["EAL"] = True
        elif programme.ib:
            choices.setdefault("Subjects", []).append(course.code)
        elif course.language and language_slot:
            choices[language_slot] = course.code
        elif course.name in arts:
            choices["The Arts"] = course.code
        else:
            choices.setdefault("Options", []).append(course.code)
    return choices


def _info(state: State, c: Course) -> dict:
    return {
        "code": c.code,
        "name": c.name,
        "lessons": c.lessons,
        "runs": bool(state.sets_of_course(c.code)),
        "language": c.language,
        "home_language": c.language_type == "home_language_programme",
    }


def selection_options(state: State, cfg: Config, code: str) -> dict:
    """The form for a programme: its slots and, for each, the courses that can fill it."""
    prog = cfg.curriculum.programmes.get(code)
    if prog is None:
        raise UnknownRecord(f"Unknown programme: {code}")
    mine = sorted(
        (c for c in state.courses.values() if code in c.programme_codes), key=lambda c: c.code
    )
    slots = []
    if prog.ib:
        combination = cfg.ib.combination
        for g, title in cfg.ib.groups.items():
            allowed = {g} if g != 6 else set(combination.sixth_subject_from_groups)
            by_name: dict[str, list[Course]] = defaultdict(list)
            for c in mine:
                if c.level in IB_LEVELS and allowed & set(c.ib_groups):
                    by_name[c.name].append(c)
            title = title if g != 6 else f"{title}, or a second subject from Groups 1-4"
            slots.append(
                {
                    "name": f"Group {g}",
                    "title": title,
                    "picks": 1,
                    "courses": [
                        {
                            "name": name,
                            "levels": [
                                {
                                    "level": "SL" if c.level == "ab_initio" else c.level,
                                    "code": c.code,
                                    "runs": bool(state.sets_of_course(c.code)),
                                }
                                for c in courses
                            ],
                        }
                        for name, courses in sorted(by_name.items())
                    ],
                }
            )
    else:
        for comp in prog.components:
            if not comp.options:
                continue
            if comp.name in LANGUAGE_SLOTS:
                courses = [c for c in mine if c.language]
            else:
                courses = [c for c in mine if c.name in comp.options and not c.language]
            slots.append(
                {
                    "name": comp.name,
                    "title": comp.name,
                    "picks": comp.picks,
                    "courses": [_info(state, c) for c in courses],
                }
            )
    return {
        "programme": code,
        "name": prog.name,
        "cycle_lessons": cfg.curriculum.cycle_lessons,
        "fixed": [{"name": c.name, "lessons": c.lessons} for c in prog.components if not c.options],
        "eal": prog.eal is not None,
        "ib": prog.ib is not None,
        "slots": slots,
    }


# ---------------------------------------------------------------- writing


def save_selection(state: State, cfg: Config, user: DemoUser, request: SelectionRequest) -> dict:
    if request.student_id is None:
        raise NotSaveable("A new student's choices can be checked, but not saved")
    student = state.students.get(request.student_id)
    if student is None:
        raise UnknownRecord(f"Unknown student: {request.student_id}")
    user.require_grade(student.grade)
    report = validate_selection(state, cfg, request)
    with connect() as conn:
        row = conn.execute(
            "insert into change_requests (type, payload, requested_by, status,"
            " validation_report, snapshot_version)"
            " values ('subject_selection', %s, %s, 'submitted', %s, %s) returning id",
            (
                Jsonb(request.model_dump()),
                user.username,
                Jsonb(report.model_dump()),
                report.snapshot_version,
            ),
        ).fetchone()
    assert row
    return {"id": row[0], "report": report}


def approve_selection(cfg: Config, user: DemoUser, rid: str, reasons: dict[str, str]) -> Report:
    """Re-check against the latest snapshot, then record the choices. One transaction: the
    request row is locked, so two approvals can't both go through, and a failure leaves
    nothing behind."""
    with connect() as conn:
        row = conn.execute(
            "select type, status, payload from change_requests where id = %s for update", (rid,)
        ).fetchone()
        if row is None or row[0] != "subject_selection":
            raise UnknownRecord(f"Unknown subject selection: {rid}")
        if row[1] != "submitted":
            raise AlreadyDecided(f"{rid} is already {row[1]}")
        request = SelectionRequest.model_validate(row[2])
        state = get_state()
        student = state.students.get(request.student_id or "")
        if student is None:
            raise UnknownRecord(f"Unknown student: {request.student_id}")
        user.require_selection_approver(student.grade)
        report = validate_selection(state, cfg, request)
        if report.status == "fail":
            raise NotApprovable("Hard rules fail: this selection can't be approved", report)
        soft = sorted({v.rule for v in report.violations if v.severity == "soft"})
        given = {r: reasons.get(r, "").strip() for r in soft}
        if missing := [r for r, why in given.items() if not why]:
            raise NotApprovable(f"Give an override reason for {', '.join(missing)}", report)

        before = conn.execute(
            "select programme_code, choices, request_id from student_selections"
            " where student_id = %s for update",
            (student.id,),
        ).fetchone()
        after = {"programme": request.programme, "choices": request.choices}
        conn.execute(
            "insert into student_selections (student_id, programme_code, choices, request_id,"
            " approved_by) values (%s, %s, %s, %s, %s) on conflict (student_id) do update set"
            " programme_code = excluded.programme_code, choices = excluded.choices,"
            " request_id = excluded.request_id, approved_by = excluded.approved_by,"
            " approved_at = now()",
            (student.id, request.programme, Jsonb(request.choices), rid, user.username),
        )
        reason_text = "; ".join(f"{r}: {why}" for r, why in given.items()) or None
        conn.execute(
            "update change_requests set status = 'approved', decided_by = %s,"
            " decision_reason = %s, validation_report = %s where id = %s",
            (user.username, reason_text, Jsonb(report.model_dump()), rid),
        )
        conn.execute(
            "insert into audit_log"
            " (request_id, action, actor, email, before, after, override_reason)"
            " values (%s, %s, %s, %s, %s, %s, %s)",
            (
                rid,
                "override" if soft else "approve",
                user.username,
                user.email,
                Jsonb({"programme": before[0], "choices": before[1], "request_id": before[2]})
                if before
                else None,
                Jsonb(after),
                reason_text,
            ),
        )
    return report
