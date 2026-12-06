"""Day 12: the approval queue, batch checks, and applying approved changes.

An approval re-checks the request against the latest snapshot and, in one transaction,
writes the change, the audit log and the change list, and bumps the snapshot version. The
request row and the snapshot row are locked (`for update`), so two approvals can't both
apply against the same version: the second waits, then re-checks against the new state.
A failure anywhere rolls the whole transaction back.
"""

from dataclasses import dataclass

from psycopg.types.json import Jsonb

from app.auth import DemoUser, OutOfScope
from app.config import Config
from app.db import connect
from app.engine import run
from app.moves import MoveRequest, resolve_move
from app.rules.base import Report, Violation
from app.selection_store import AlreadyDecided, NotApprovable, approve_selection
from app.state import Change, Lesson, State, UnknownRecord, get_state
from app.timetable import BadChange, ChangeRequest, resolve

TIMETABLE_TYPES = {"room_change", "lesson_move", "lesson_swap", "teacher_reassign"}
APPLIED_TYPES = TIMETABLE_TYPES | {"set_move"}  # approving these changes the timetable


class StaleSnapshot(Exception):
    """The timetable moved on since the approver looked, and the re-check now gives a
    different status (HTTP 409). The approver decides again on the new report."""

    def __init__(self, message: str, report: Report):
        super().__init__(message)
        self.report = report


@dataclass(frozen=True)
class Trial:
    report: Report
    change: Change


def trial(state: State, cfg: Config, user: DemoUser, kind: str, payload: dict) -> Trial:
    """Check a saved request against a state, and the change it would make."""
    if kind in TIMETABLE_TYPES:
        t = resolve(state, cfg, user, ChangeRequest.model_validate(payload))
        return Trial(run("timetable", t, cfg, state.version), Change(lessons=t.moved))
    if kind == "set_move":
        sid = payload["student_id"]
        move = MoveRequest.model_validate(payload)
        m = resolve_move(state, cfg, sid, move)
        change = Change(add=((sid, move.to_set),), remove=((sid, move.from_set),))
        return Trial(run("move", m, cfg, state.version), change)
    raise BadChange(f"{kind} requests aren't applied to the timetable")


# ---------------------------------------------------------------- the queue


def _summary(kind: str, p: dict) -> str:
    if kind in TIMETABLE_TYPES:
        c = p["changes"][0]
        if c["type"] == "lesson_swap":
            return (
                f"Swap {c['a']['set']} {c['a']['period']} with {c['b']['set']} {c['b']['period']}"
            )
        target = {
            "room_change": lambda: f"room {c['room']}",
            "lesson_move": lambda: c["to_period"] + (f" in {c['room']}" if c.get("room") else ""),
            "reassign": lambda: f"teacher {c['teacher']}",
        }[c["type"]]()
        return f"{c['set']} {c['period']} → {target}"
    if kind == "set_move":
        return f"{p['student_id']}: {p['from_set']} → {p['to_set']}"
    if kind == "subject_selection":
        return f"{p.get('student_id')}: {p.get('programme')} subject selection"
    return f"New {p.get('request', {}).get('programme', '')} student: {len(p.get('sets', []))} sets"


def _student_grade(state: State, p: dict) -> int | None:
    s = state.students.get(p.get("student_id") or "")
    return s.grade if s else None


def _visible(state: State, user: DemoUser, kind: str, p: dict, requested_by: str) -> bool:
    """Timetabler: everything except subject selections. Coordinators: subject selections
    for their grades. Teachers: their own requests."""
    if user.role == "timetabler":
        return kind != "subject_selection" or _student_grade(state, p) in (7, 8)
    if user.role.endswith("_coordinator"):
        return kind == "subject_selection" and _student_grade(state, p) in user.grades
    return requested_by == user.username


def queue(
    cfg: Config, user: DemoUser, kind: str | None = None, status: str | None = None
) -> list[dict]:
    """Requests in the user's scope. A submitted request checked against an older snapshot
    is re-checked now; the stored report is kept, so "was green, now red" stays visible."""
    state = get_state()
    sql = (
        "select id, type, payload, requested_by, status, validation_report, snapshot_version,"
        " created_at, decided_by, decision_reason from change_requests"
        " where (%(type)s::text is null or type = %(type)s)"
        " and (%(status)s::text is null or status = %(status)s) order by created_at, id"
    )
    with connect() as conn:
        rows = conn.execute(sql, {"type": kind, "status": status}).fetchall()
    found = []
    for rid, k, p, by, st, report, version, created, decided_by, why in rows:
        if not _visible(state, user, k, p, by):
            continue
        current = None
        if st == "submitted" and k in APPLIED_TYPES and (version or 0) < state.version:
            try:
                current = trial(state, cfg, user, k, p).report
            except (UnknownRecord, BadChange, OutOfScope) as e:
                v = Violation(rule="STALE", severity="hard", message=str(e), entities=[rid])
                current = Report.of([v], state.version)
        found.append(
            {
                "id": rid,
                "type": k,
                "summary": _summary(k, p),
                "requested_by": by,
                "status": st,
                "created_at": created.isoformat(),
                "snapshot_version": version,
                "report": report,
                "current": current,  # None: the stored report is up to date
                "decided_by": decided_by,
                "decision_reason": why,
            }
        )
    return found


# ---------------------------------------------------------------- batch check


def _load(rids: list[str]) -> list[tuple[str, str, dict]]:
    with connect() as conn:
        rows = conn.execute(
            "select id, type, payload from change_requests where id = any(%s)", (rids,)
        ).fetchall()
    by_id = {r[0]: r for r in rows}
    if missing := [r for r in rids if r not in by_id]:
        raise UnknownRecord(f"Unknown request: {', '.join(missing)}")
    return [by_id[r] for r in rids]


def batch_validate(cfg: Config, user: DemoUser, rids: list[str]) -> dict:
    """Apply the requests in order to one trial copy. A request that passes alone but fails
    after the ones before it gets BATCH_CONFLICT, naming it and the request it clashes with."""
    if user.role != "timetabler":
        raise OutOfScope(f"{user.username} can't check timetable requests together")
    state = get_state()
    requests = _load(rids)
    severity = cfg.rules.rules["BATCH_CONFLICT"].severity
    alone = {rid: trial(state, cfg, user, k, p) for rid, k, p in requests}
    current, done, results = state, [], []
    for rid, k, p in requests:
        broken = None
        try:
            t = trial(current, cfg, user, k, p)
            report, current = t.report, current.apply(t.change)
        except (UnknownRecord, BadChange) as e:  # an earlier request moved this lesson
            report, broken = Report.of([], state.version), str(e)
        if broken or (report.status == "fail" and alone[rid].report.status != "fail"):
            failed = broken or ", ".join(
                sorted({v.rule for v in report.violations if v.severity == "hard"})
            )
            other = next(
                (j for j in done if _fails_after(state, cfg, user, alone[j].change, k, p)),
                done[-1] if done else rid,
            )
            conflict = Violation(
                rule="BATCH_CONFLICT",
                severity=severity,
                message=f"{rid} passes alone but fails after {other}: {failed}.",
                entities=[other, rid],
            )
            report = Report.of([*report.violations, conflict], state.version)
        done.append(rid)
        results.append({"id": rid, "alone": alone[rid].report, "together": report})
    worst = max((r["together"].status for r in results), key=["pass", "warn", "fail"].index)
    return {"status": worst, "snapshot_version": state.version, "requests": results}


def _fails_after(state, cfg, user, change: Change, kind: str, payload: dict) -> bool:
    try:
        return trial(state.apply(change), cfg, user, kind, payload).report.status == "fail"
    except (UnknownRecord, BadChange):
        return True


# ---------------------------------------------------------------- deciding


def _lesson(x: Lesson) -> dict:
    return {"set": x.set_code, "period": x.period, "teacher": x.teacher, "room": x.room}


def _change_rows(change: Change) -> list[tuple[str, dict]]:
    """The change list: one row per field to change in iSAMS, in order."""
    rows = []
    for old, new in change.lessons:
        for name in ("period", "room", "teacher"):
            a, b = getattr(old, name), getattr(new, name)
            if a != b:
                fields = {
                    "student": None,
                    "set": old.set_code,
                    "period": old.period,
                    "field": name,
                    "from": a,
                    "to": b,
                    "at": new.period,  # where the lesson is now: the viewer outlines it
                }
                rows.append((f"{old.set_code} {old.period}: {name} {a} → {b}", fields))
    for (sid, to_set), (_, from_set) in zip(change.add, change.remove, strict=True):
        fields = {"student": sid, "set": None, "period": None, "field": "set"}
        rows.append(
            (f"{sid}: leave {from_set}, join {to_set}", fields | {"from": from_set, "to": to_set})
        )
    return rows


def _write(conn, change: Change) -> None:
    # Delete, then insert: a swap within one set would trip unique (set, period) otherwise.
    for old, _ in change.lessons:
        conn.execute(
            "delete from lessons where set_code = %s and period_id = %s",
            (old.set_code, old.period),
        )
    for _, new in change.lessons:
        conn.execute(
            "insert into lessons (set_code, period_id, teacher_code, room_code)"
            " values (%s, %s, %s, %s)",
            (new.set_code, new.period, new.teacher, new.room),
        )
    for sid, code in change.remove:
        conn.execute("delete from enrolments where student_id = %s and set_code = %s", (sid, code))
    for sid, code in change.add:
        conn.execute(
            "insert into enrolments (student_id, set_code, source) values (%s, %s, 'request')",
            (sid, code),
        )


def _audit(change: Change) -> tuple[dict, dict]:
    if change.lessons:
        return (
            {"lessons": [_lesson(o) for o, _ in change.lessons]},
            {"lessons": [_lesson(n) for _, n in change.lessons]},
        )
    return (
        {"enrolments": [list(x) for x in change.remove]},
        {"enrolments": [list(x) for x in change.add]},
    )


def approve(
    cfg: Config,
    user: DemoUser,
    rid: str,
    reasons: dict[str, str] | None = None,
    seen_version: int | None = None,
    seen_status: str | None = None,
) -> dict:
    """Approve (no reasons) or override (a reason for each soft rule). Re-checks, applies,
    audits, bumps the snapshot and adds to the change list, all in one transaction."""
    override = reasons is not None
    reasons = reasons or {}
    with connect() as conn:
        found = conn.execute("select type from change_requests where id = %s", (rid,)).fetchone()
    if found is None:
        raise UnknownRecord(f"Unknown request: {rid}")
    if found[0] == "subject_selection":  # day 7 logic: records the choices only
        report = approve_selection(cfg, user, rid, reasons)
        return {"id": rid, "status": "approved", "report": report, "snapshot_version": None}
    if found[0] not in APPLIED_TYPES:
        raise BadChange(f"Approving {found[0]} requests isn't in the demo yet")
    if user.role != "timetabler":
        raise OutOfScope(f"{user.username} can't approve {found[0]} requests")

    with connect() as conn:
        row = conn.execute(
            "select type, status, payload from change_requests where id = %s for update", (rid,)
        ).fetchone()
        assert row
        kind, status, payload = row
        if status != "submitted":
            raise AlreadyDecided(f"{rid} is already {status}")
        version = conn.execute("select version from snapshot where id = 1 for update").fetchone()
        assert version
        state = get_state()  # the snapshot row is locked, so this is the latest state
        if state.version != version[0]:
            raise StaleSnapshot(
                "The snapshot changed while loading: try again", Report.of([], version[0])
            )
        t = trial(state, cfg, user, kind, payload)
        report = t.report
        if (
            seen_version is not None
            and seen_version != state.version
            and seen_status != report.status
        ):
            raise StaleSnapshot(
                f"The timetable moved on (v{seen_version} → v{state.version}) and {rid} is now"
                f" {report.status}: check it again",
                report,
            )
        if report.status == "fail":
            raise NotApprovable("Hard rules fail: this request can't be approved", report)
        soft = sorted({v.rule for v in report.violations if v.severity == "soft"})
        if soft and not override:
            raise NotApprovable(f"Soft rules need an override reason: {', '.join(soft)}", report)
        given = {r: reasons.get(r, "").strip() for r in soft}
        if missing := [r for r, why in given.items() if not why]:
            raise NotApprovable(f"Give an override reason for {', '.join(missing)}", report)
        reason_text = "; ".join(f"{r}: {why}" for r, why in given.items()) or None

        _write(conn, t.change)
        new_version = state.version + 1
        conn.execute(
            "update snapshot set version = %s, updated_at = now() where id = 1", (new_version,)
        )
        for seq, (description, fields) in enumerate(_change_rows(t.change), start=1):
            conn.execute(
                "insert into change_list (request_id, seq, description, fields)"
                " values (%s, %s, %s, %s)",
                (rid, seq, description, Jsonb(fields)),
            )
        conn.execute(
            "update change_requests set status = 'approved', decided_by = %s,"
            " decision_reason = %s, validation_report = %s, snapshot_version = %s where id = %s",
            (user.username, reason_text, Jsonb(report.model_dump()), state.version, rid),
        )
        before, after = _audit(t.change)
        conn.execute(
            "insert into audit_log"
            " (request_id, action, actor, email, before, after, override_reason)"
            " values (%s, %s, %s, %s, %s, %s, %s)",
            (
                rid,
                "override" if soft else "approve",
                user.username,
                user.email,
                Jsonb(before | {"snapshot_version": state.version}),
                Jsonb(after | {"snapshot_version": new_version}),
                reason_text,
            ),
        )
    return {"id": rid, "status": "approved", "report": report, "snapshot_version": new_version}


def reject(user: DemoUser, rid: str, reason: str) -> dict:
    if not reason.strip():
        raise BadChange("Give a reason for rejecting")
    state = get_state()
    with connect() as conn:
        row = conn.execute(
            "select type, status, payload from change_requests where id = %s for update", (rid,)
        ).fetchone()
        if row is None:
            raise UnknownRecord(f"Unknown request: {rid}")
        kind, status, payload = row
        if kind == "subject_selection":
            user.require_selection_approver(_student_grade(state, payload) or 0)
        elif user.role != "timetabler":
            raise OutOfScope(f"{user.username} can't reject {kind} requests")
        if status != "submitted":
            raise AlreadyDecided(f"{rid} is already {status}")
        conn.execute(
            "update change_requests set status = 'rejected', decided_by = %s,"
            " decision_reason = %s where id = %s",
            (user.username, reason.strip(), rid),
        )
        conn.execute(
            "insert into audit_log (request_id, action, actor, email, before, after)"
            " values (%s, 'reject', %s, %s, %s, %s)",
            (
                rid,
                user.username,
                user.email,
                Jsonb({"status": status}),
                Jsonb({"status": "rejected"}),
            ),
        )
    return {"id": rid, "status": "rejected"}


# ---------------------------------------------------------------- change list


def change_list(pending_only: bool = False) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            "select c.id, c.request_id, c.seq, c.description, c.fields, c.approved_at,"
            " c.applied_at, c.applied_by from change_list c"
            " where not %s or c.applied_at is null order by c.approved_at, c.request_id, c.seq",
            (pending_only,),
        ).fetchall()
    return [
        {
            "id": i,
            "request_id": rid,
            "seq": seq,
            "description": d,
            "fields": f,
            "approved_at": a.isoformat(),
            "applied_at": b.isoformat() if b else None,
            "applied_by": by,
        }
        for i, rid, seq, d, f, a, b, by in rows
    ]


def mark_applied(user: DemoUser, change_id: int) -> dict:
    """The change was entered in iSAMS. When every row of a request is, it becomes applied."""
    if user.role != "timetabler":
        raise OutOfScope(f"{user.username} can't mark changes as applied")
    with connect() as conn:
        row = conn.execute(
            "update change_list set applied_at = now(), applied_by = %s"
            " where id = %s and applied_at is null returning request_id",
            (user.username, change_id),
        ).fetchone()
        if row is None:
            raise UnknownRecord(f"No pending change {change_id}")
        left = conn.execute(
            "select count(*) from change_list where request_id = %s and applied_at is null",
            (row[0],),
        ).fetchone()
        done = bool(left and left[0] == 0)
        if done:
            conn.execute("update change_requests set status = 'applied' where id = %s", (row[0],))
        conn.execute(
            "insert into audit_log (request_id, action, actor, email, after)"
            " values (%s, 'mark_applied', %s, %s, %s)",
            (
                row[0],
                user.username,
                user.email,
                Jsonb({"change_id": change_id, "request_applied": done}),
            ),
        )
    return {"id": change_id, "request_id": row[0], "request_applied": done}


CSV_COLUMNS = [
    "request_id",
    "seq",
    "description",
    "student",
    "set",
    "period",
    "field",
    "from",
    "to",
]


def export_rows() -> list[list]:
    """shortcut: a stub CSV until the real iSAMS import format is known (BEHAVIOUR.md 5.7)."""
    return [
        [c["request_id"], c["seq"], c["description"]]
        + [c["fields"].get(k) or "" for k in CSV_COLUMNS[3:]]
        for c in change_list(pending_only=True)
    ]


def pending_lessons() -> set[tuple[str, str]]:
    """(set, period) of lessons with approved changes not yet entered in iSAMS.
    shortcut: a lesson changed twice may also outline its first new slot; fine for the demo."""
    return {
        (c["fields"]["set"], c["fields"]["at"])
        for c in change_list(pending_only=True)
        if c["fields"].get("at")
    }
