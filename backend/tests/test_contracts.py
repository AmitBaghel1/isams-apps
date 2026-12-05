"""Day 12b: the response shapes the screens read (frontend/src/lib/api.ts), pinned.

A change to one endpoint can't silently break a screen. Adding, renaming or removing a field
fails here: update api.ts and this test together, with the owner's approval (AGENTS.md:
API shapes are a shared contract).
"""

from fastapi.testclient import TestClient

from app.main import app
from app.state import get_state

client = TestClient(app)

USER = {"display_name", "grades", "role", "teacher_code", "username"}
REPORT = {"snapshot_version", "status", "suggestions", "total_lessons", "violations"}
VIOLATION = {"entities", "message", "rule", "severity"}
SUGGESTION = {"detail", "entities", "kind"}
LESSON = {
    "course",
    "course_name",
    "day",
    "pending",
    "period",
    "period_id",
    "room",
    "set",
    "teacher",
    "week",
}


def get(path, user="timetabler"):
    found = client.get(path, headers={"X-Demo-User": user})
    assert found.status_code == 200, found.text
    return found.json()


def post(path, body, user="timetabler", status=200):
    found = client.post(path, json=body, headers={"X-Demo-User": user})
    assert found.status_code == status, found.text
    return found.json()


def check_report(report):
    assert set(report) == REPORT
    for v in report["violations"]:
        assert set(v) == VIOLATION
    for s in report["suggestions"]:
        assert set(s) == SUGGESTION


def test_users_and_health(db_status):
    assert set(get("/me")) == USER
    assert all(set(u) == USER for u in get("/demo/users"))
    assert set(client.get("/health").json()) == {"db", "llm", "snapshot_version", "status"}


def test_students_and_selections(db_status):
    hit = get("/students?q=S00")[0]
    assert set(hit) == {"band", "grade", "id", "name", "programme", "tutor_group"}
    sid = get_state().students_of_set("9CHE-1")[0]
    selection = get(f"/students/{sid}/selection")
    assert set(selection) == {
        "approved",
        "choices",
        "differs",
        "programme",
        "record",
        "student_id",
    }
    assert set(selection["record"]) == {
        "band",
        "grade",
        "home_language",
        "id",
        "mtl_status",
        "name",
        "residency",
        "tutor_group",
    }
    options = get("/selections/options/IGCSE_A")
    assert set(options) == {"cycle_lessons", "eal", "fixed", "ib", "name", "programme", "slots"}
    assert set(options["slots"][0]) == {"courses", "name", "picks", "title"}


def test_seat_board_and_moves(db_status):
    assert set(get("/sets?grade=9")[0]) == {
        "below_min",
        "block",
        "capacity",
        "code",
        "course",
        "course_name",
        "grade",
        "min_size",
        "room",
        "shares_with",
        "size",
        "teacher",
        "unbalanced",
    }
    sid = get_state().students_of_set("9L2CHI-2")[0]
    body = post(f"/students/{sid}/move/validate", {"from_set": "9L2CHI-2", "to_set": "9L2CHI-1"})
    assert set(body) == {"report", "sets"}
    check_report(body["report"])
    assert set(body["sets"][0]) == {"after", "before", "capacity", "code", "course", "min_size"}


def test_timetables(db_status):
    teacher = get("/timetable/teacher/T162")
    assert set(teacher) == {"id", "kind", "lessons"}
    assert set(teacher["lessons"][0]) == LESSON
    sid = get_state().students_of_set("9CHE-1")[0]
    student = get(f"/timetable/student/{sid}")
    assert set(student) == {"id", "kind", "lessons", "sets", "student_id"}
    assert set(student["lessons"][0]) == LESSON
    options = get("/timetable/options")
    assert set(options) == {"periods", "rooms", "teachers"}
    assert set(options["rooms"][0]) == {"block", "capacity", "code", "type"}


def test_change_requests_queue_and_change_list(restore):
    change = {"type": "room_change", "set": "9CHE-1", "period": "B-MON-P2", "room": "L02"}
    check_report(post("/requests/validate", {"changes": [change]}))
    saved = post("/requests", {"changes": [change | {"room": "L18"}]}, status=201)
    assert set(saved) == {"id", "report"}
    check_report(saved["report"])
    item = next(x for x in get("/requests") if x["id"] == saved["id"])
    assert set(item) == {
        "created_at",
        "current",
        "decided_by",
        "decision_reason",
        "id",
        "report",
        "requested_by",
        "snapshot_version",
        "status",
        "summary",
        "type",
    }
    batch = post("/requests/batch/validate", {"ids": [saved["id"]]})
    assert set(batch) == {"requests", "snapshot_version", "status"}
    assert set(batch["requests"][0]) == {"alone", "id", "together"}
    approved = post(f"/requests/{saved['id']}/approve", {})
    assert set(approved) == {"id", "report", "snapshot_version", "status"}
    row = get("/changes")[0]
    assert set(row) == {
        "applied_at",
        "applied_by",
        "approved_at",
        "description",
        "fields",
        "id",
        "request_id",
        "seq",
    }
    assert set(post(f"/changes/{row['id']}/applied", {})) == {"id", "request_applied", "request_id"}


def test_placement_and_selection_checks(db_status):
    profile = {
        "grade": 11,
        "residency": "International",
        "mtl_status": "Not applicable",
        "home_language": "Korean",
    }
    subjects = ["IB-ENGLIT-SL", "IB-KORB-SL", "IB-ECO-HL", "IB-CHE-HL", "IB-MAA-SL", "IB-BIO-HL"]
    request = {"student": profile, "programme": "IBDP", "choices": {"Subjects": subjects}}
    check_report(post("/selections/validate", request))
    found = post("/placement/search", request)
    assert set(found) == {"no_set", "report", "required", "results", "searched"}
    top = found["results"][0]
    assert set(top) == {"lessons", "rank", "report", "sets"}
    assert set(top["sets"][0]) == {"capacity", "code", "course", "course_name", "joining", "size"}
    assert set(top["lessons"][0]) == LESSON
