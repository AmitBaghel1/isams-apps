"""Day 12: approvals, batch checks, the audit log and the change list (seeded DB).

Approving changes the database, so each test restores lessons, enrolments, the snapshot
version and the requests it made.
"""

import threading

import pytest
from fastapi.testclient import TestClient

from app import approval
from app.config import load_config
from app.db import connect
from app.main import app
from app.settings import settings
from app.state import get_state

client = TestClient(app)
CFG = load_config(settings.config_dir)
LESSON_COLS = "set_code, period_id, teacher_code, room_code"

SCENARIO_9 = (
    {"type": "room_change", "set": "9CHE-1", "period": "B-MON-P2", "room": "L18"},
    {"type": "room_change", "set": "8SCI-1", "period": "B-MON-P2", "room": "L18"},
)


@pytest.fixture
def restore(db_status):
    with connect() as conn:
        lessons = conn.execute(f"select {LESSON_COLS} from lessons").fetchall()
        enrolments = conn.execute("select * from enrolments").fetchall()
        known = [r[0] for r in conn.execute("select id from change_requests").fetchall()]
        audit = conn.execute("select coalesce(max(id), 0) from audit_log").fetchone()
    yield
    with connect() as conn:
        conn.execute("set local statement_timeout = 30000")
        conn.execute("delete from change_requests where not (id = any(%s))", (known,))
        conn.execute("delete from audit_log where id > %s", audit)
        conn.execute("delete from lessons")
        with conn.cursor().copy(f"copy lessons ({LESSON_COLS}) from stdin") as cp:
            for row in lessons:
                cp.write_row(row)
        conn.execute("delete from enrolments")
        with conn.cursor().copy("copy enrolments from stdin") as cp:
            for row in enrolments:
                cp.write_row(row)
        conn.execute("update snapshot set version = 1")


def call(method, path, user="timetabler", **kw):
    return client.request(method, path, headers={"X-Demo-User": user}, **kw)


def submit(change, user="timetabler") -> str:
    saved = call("POST", "/requests", user, json={"changes": [change]})
    assert saved.status_code == 201, saved.text
    return saved.json()["id"]


def version() -> int:
    with connect() as conn:
        row = conn.execute("select version from snapshot").fetchone()
    assert row
    return row[0]


def status_of(rid) -> str:
    with connect() as conn:
        row = conn.execute("select status from change_requests where id = %s", (rid,)).fetchone()
    assert row
    return row[0]


def test_scenario_9_green_alone_red_together(restore):
    a, b = (submit(c) for c in SCENARIO_9)
    found = call("POST", "/requests/batch/validate", json={"ids": [a, b]}).json()
    assert found["status"] == "fail"
    first, second = found["requests"]
    assert first["alone"]["status"] == second["alone"]["status"] == "pass"
    assert first["together"]["status"] == "pass"
    conflict = next(v for v in second["together"]["violations"] if v["rule"] == "BATCH_CONFLICT")
    assert conflict["severity"] == "hard" and conflict["entities"] == [a, b]
    assert "ROOM_FREE" in conflict["message"]


def test_batch_check_is_for_the_timetabler(restore):
    a = submit(SCENARIO_9[0])
    assert (
        call("POST", "/requests/batch/validate", "teacher01", json={"ids": [a]}).status_code == 403
    )


def test_approving_a_red_request_is_refused(restore):
    rid = submit({"type": "room_change", "set": "9CHE-1", "period": "B-MON-P2", "room": "L02"})
    refused = call("POST", f"/requests/{rid}/approve")
    assert refused.status_code == 409 and refused.json()["report"]["status"] == "fail"
    assert status_of(rid) == "submitted" and version() == 1


def _warn_change():
    """Scenario: Maths into a free lab, soft ROOM_TYPE (as in test_timetable)."""
    state = get_state()
    booked = lambda p: {x.room for x in state.lessons_at(p)}  # noqa: E731
    for x in state.lessons:
        if x.set_code != "9MAT-1":
            continue
        labs = [
            r.code
            for r in state.rooms.values()
            if r.type == "Science Lab" and r.code not in booked(x.period)
        ]
        if labs:
            return {"type": "room_change", "set": "9MAT-1", "period": x.period, "room": labs[0]}
    raise AssertionError("no free lab for 9MAT-1")


def test_an_amber_approval_needs_a_reason_for_each_soft_rule(restore):
    rid = submit(_warn_change())
    assert call("POST", f"/requests/{rid}/approve").status_code == 409
    no_reason = call("POST", f"/requests/{rid}/override", json={"reasons": {"ROOM_TYPE": " "}})
    assert no_reason.status_code == 409 and status_of(rid) == "submitted"
    done = call("POST", f"/requests/{rid}/override", json={"reasons": {"ROOM_TYPE": "Exam week"}})
    assert done.status_code == 200 and version() == 2
    with connect() as conn:
        row = conn.execute(
            "select action, override_reason from audit_log where request_id = %s", (rid,)
        ).fetchone()
    assert row == ("override", "ROOM_TYPE: Exam week")


def test_approval_applies_audits_and_adds_to_the_change_list(restore):
    rid = submit(SCENARIO_9[0], "teacher01")
    assert call("POST", f"/requests/{rid}/approve", "teacher01").status_code == 403
    done = call("POST", f"/requests/{rid}/approve")
    assert done.status_code == 200 and done.json()["snapshot_version"] == 2
    assert get_state().lesson("9CHE-1", "B-MON-P2").room == "L18"
    with connect() as conn:
        before, after = conn.execute(
            "select before, after from audit_log where request_id = %s and action = 'approve'",
            (rid,),
        ).fetchone()  # ty: ignore[not-iterable]
        (change_id,) = conn.execute(
            "select id from change_list where request_id = %s", (rid,)
        ).fetchone()  # ty: ignore[not-iterable]
    assert before["lessons"][0]["room"] == "L01" and before["snapshot_version"] == 1
    assert after["lessons"][0]["room"] == "L18" and after["snapshot_version"] == 2
    assert call("POST", f"/requests/{rid}/approve").status_code == 409  # already decided

    # Approved, not yet entered in iSAMS: outlined in the viewer, listed in the CSV.
    lessons = call("GET", "/timetable/set/9CHE-1").json()["lessons"]
    assert [x["period_id"] for x in lessons if x["pending"]] == ["B-MON-P2"]
    csv = call("GET", "/export/changes.csv").text.splitlines()
    assert csv[0].startswith("request_id,seq,description") and f"{rid},1," in csv[1]
    assert csv[1].endswith("room,L01,L18")

    applied = call("POST", f"/changes/{change_id}/applied").json()
    assert applied["request_applied"] and status_of(rid) == "applied"
    assert len(call("GET", "/export/changes.csv").text.splitlines()) == 1


def test_a_swap_applies_both_lessons(restore):
    """Scenario 3 (Day 10): two lessons of different sets trade slots."""
    swap = {
        "type": "lesson_swap",
        "a": {"set": "7GEO-2", "period": "A-TUE-P3"},
        "b": {"set": "7HIS-2", "period": "A-TUE-P5"},
    }
    before = get_state()
    geo, his = before.lesson("7GEO-2", "A-TUE-P3"), before.lesson("7HIS-2", "A-TUE-P5")
    rid = submit(swap)
    assert call("POST", f"/requests/{rid}/approve").status_code == 200
    state = get_state()
    assert state.lesson("7GEO-2", "A-TUE-P5").room == his.room
    assert state.lesson("7HIS-2", "A-TUE-P3").room == geo.room
    assert len(state.lessons) == len(before.lessons)


def test_the_queue_rechecks_stale_requests(restore):
    a, b = (submit(c) for c in SCENARIO_9)
    call("POST", f"/requests/{a}/approve")
    item = next(x for x in call("GET", "/requests?status=submitted").json() if x["id"] == b)
    assert item["report"]["status"] == "pass" and item["snapshot_version"] == 1
    assert item["current"]["status"] == "fail" and item["current"]["snapshot_version"] == 2
    mine = call("GET", "/requests", "teacher01").json()
    assert mine == []  # the timetabler made these


def test_a_stale_approval_fails_with_stale_snapshot(restore):
    a, b = (submit(c) for c in SCENARIO_9)
    call("POST", f"/requests/{a}/approve")
    stale = call("POST", f"/requests/{b}/approve", json={"seen_version": 1, "seen_status": "pass"})
    assert stale.status_code == 409 and "moved on" in stale.json()["detail"]
    assert stale.json()["report"]["status"] == "fail"


def test_concurrent_approvals_cant_both_apply(restore):
    a, b = (submit(c) for c in SCENARIO_9)
    codes: dict[str, int] = {}
    go = threading.Barrier(2)

    def approve(rid):
        go.wait()
        codes[rid] = call("POST", f"/requests/{rid}/approve").status_code

    threads = [threading.Thread(target=approve, args=(r,)) for r in (a, b)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(codes.values()) == [200, 409]  # the second re-checked: ROOM_FREE
    assert version() == 2


def test_a_failure_partway_leaves_the_database_unchanged(restore, monkeypatch):
    rid = submit(SCENARIO_9[0])

    def boom(change):
        raise RuntimeError("disk full")

    monkeypatch.setattr(approval, "_change_rows", boom)  # after the lessons are written
    with pytest.raises(RuntimeError):
        approval.approve(CFG, approval_user(), rid)
    assert status_of(rid) == "submitted" and version() == 1
    assert get_state().lesson("9CHE-1", "B-MON-P2").room == "L01"
    with connect() as conn:
        assert conn.execute(
            "select count(*) from audit_log where request_id = %s", (rid,)
        ).fetchone() == (0,)


def approval_user():
    from app.auth import current_user

    return current_user("timetabler")


def test_reject_needs_a_reason(restore):
    rid = submit(SCENARIO_9[0])
    assert call("POST", f"/requests/{rid}/reject", json={"reason": ""}).status_code == 400
    assert (
        call("POST", f"/requests/{rid}/reject", "teacher01", json={"reason": "x"}).status_code
        == 403
    )
    done = call("POST", f"/requests/{rid}/reject", json={"reason": "Lab closed"})
    assert done.status_code == 200 and status_of(rid) == "rejected"
