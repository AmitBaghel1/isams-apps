"""Day 11: the timetable viewer's scope and POST /requests (seeded DB)."""

import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.main import app
from app.state import get_state

client = TestClient(app)


def get(path, user):
    return client.get(path, headers={"X-Demo-User": user})


def teacher_code(user):
    return get("/me", user).json()["teacher_code"]


@pytest.fixture
def cleanup(db_status):
    made: list[str] = []
    yield made
    with connect() as conn:
        conn.execute("delete from change_requests where id = any(%s)", (made,))


def test_a_teacher_cant_view_another_teachers_timetable(db_status):
    mine, theirs = teacher_code("teacher01"), teacher_code("teacher02")
    assert get(f"/timetable/teacher/{mine}", "teacher01").status_code == 200
    assert get(f"/timetable/teacher/{theirs}", "teacher01").status_code == 403


def test_a_teacher_sees_only_their_own_sets(db_status):
    assert get("/timetable/set/9CHE-1", "teacher01").status_code == 200
    assert get("/timetable/set/11ECOHL-1", "teacher01").status_code == 403
    assert get("/timetable/room/L01", "teacher01").status_code == 403
    sid = get_state().students_of_set("9CHE-1")[0]
    assert get(f"/timetable/student/{sid}", "teacher01").status_code == 403


def test_coordinators_see_their_grades_and_any_teacher_or_room(db_status):
    state = get_state()
    g9 = next(s.id for s in state.students.values() if s.grade == 9)
    g11 = next(s.id for s in state.students.values() if s.grade == 11)
    assert get(f"/timetable/student/{g9}", "igcsecoord").status_code == 200
    assert get(f"/timetable/student/{g11}", "igcsecoord").status_code == 403
    assert get("/timetable/set/11ECOHL-1", "igcsecoord").status_code == 403
    assert get(f"/timetable/teacher/{teacher_code('teacher02')}", "igcsecoord").status_code == 200
    assert get("/timetable/room/L01", "igcsecoord").status_code == 200


def test_the_timetabler_sees_everything(db_status):
    for path in ("/timetable/room/L01", "/timetable/set/11ECOHL-1", "/timetable/teacher/T101"):
        assert get(path, "timetabler").status_code == 200
    assert get("/timetable/planet/X", "timetabler").status_code == 404
    assert get("/timetable/room/NOPE", "timetabler").status_code == 404


def test_timetable_shape(db_status):
    body = get(f"/timetable/teacher/{teacher_code('teacher01')}", "teacher01").json()
    assert body["kind"] == "teacher" and body["lessons"]
    assert set(body["lessons"][0]) >= {"period_id", "week", "day", "period", "set", "room"}
    sid = get_state().students_of_set("9CHE-1")[0]
    student = get(f"/timetable/student/{sid}", "timetabler").json()
    assert student["student_id"] == sid and "9CHE-1" in student["sets"]  # day 8 shape kept


def test_options_list_rooms_teachers_and_teaching_periods(db_status):
    body = get("/timetable/options", "teacher01").json()
    assert len(body["periods"]) == 50 and all("-TG" not in p for p in body["periods"])
    assert {"code", "type", "capacity", "block"} <= set(body["rooms"][0])
    assert "T101" in body["teachers"]


def post(body, user):
    return client.post("/requests", json=body, headers={"X-Demo-User": user})


def test_saving_rechecks_and_stores_the_report(cleanup):
    change = {"type": "room_change", "set": "9CHE-1", "period": "B-MON-P2", "room": "L02"}
    saved = post({"changes": [change]}, "teacher01")
    assert saved.status_code == 201
    cleanup.append(saved.json()["id"])
    assert saved.json()["report"]["status"] == "fail"  # scenario 1: saved so the approver sees it
    with connect() as conn:
        row = conn.execute(
            "select type, status, requested_by, snapshot_version,"
            " validation_report->>'status', payload from change_requests where id = %s",
            (saved.json()["id"],),
        ).fetchone()
    assert row == ("room_change", "submitted", "teacher01", 1, "fail", {"changes": [change]})


def test_reassign_is_stored_as_teacher_reassign(cleanup):
    change = {"type": "reassign", "set": "9CHE-1", "period": "B-MON-P2", "teacher": "T101"}
    saved = post({"changes": [change]}, "timetabler")
    cleanup.append(saved.json()["id"])
    with connect() as conn:
        row = conn.execute(
            "select type from change_requests where id = %s", (saved.json()["id"],)
        ).fetchone()
    assert row == ("teacher_reassign",)


def test_a_request_holds_one_change_in_the_users_scope(db_status):
    change = {"type": "room_change", "set": "9CHE-1", "period": "B-MON-P2", "room": "L18"}
    assert post({"changes": [change, change]}, "teacher01").status_code == 400
    assert post({"changes": [change]}, "teacher02").status_code == 403


def test_a_move_can_take_a_room_too(db_status):
    """Scenario 2's suggestion "A-FRI-P4 in 3G14" is one change that passes."""
    body = {
        "changes": [
            {
                "type": "lesson_move",
                "set": "11ECOHL-1",
                "period": "A-TUE-P5",
                "to_period": "A-FRI-P4",
                "room": "3G14",
            }
        ]
    }
    found = client.post("/requests/validate", json=body, headers={"X-Demo-User": "teacher02"})
    assert found.json()["status"] == "pass"
