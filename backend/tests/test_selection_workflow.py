"""Day 7: search, pre-fill, slot options, save and approve a subject selection (seeded DB)."""

import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.main import app
from app.state import get_state

client = TestClient(app)


def as_user(username):
    return {"X-Demo-User": username}


@pytest.fixture
def cleanup(db_status):
    """Removes the requests and approved selections a test creates."""
    made: list[str] = []
    yield made
    with connect() as conn:
        conn.execute("delete from student_selections where request_id = any(%s)", (made,))
        conn.execute("delete from audit_log where request_id = any(%s)", (made,))
        conn.execute("delete from change_requests where id = any(%s)", (made,))


def a_student(grade, programme_prefix=""):
    state = get_state()
    return next(
        s
        for s in sorted(state.students.values(), key=lambda s: s.id)
        if s.grade == grade and s.programme.startswith(programme_prefix)
    )


def prefill(sid, user):
    response = client.get(f"/students/{sid}/selection", headers=as_user(user))
    assert response.status_code == 200
    return response.json()


def save(body, user):
    response = client.post("/selections", json=body, headers=as_user(user))
    return response


# ---------------------------------------------------------------- reading


def test_search_is_limited_to_the_users_grades(db_status):
    found = client.get("/students?q=S0", headers=as_user("ibcoord")).json()
    assert found and all(s["grade"] in (11, 12) for s in found)
    assert client.get("/students?q=S0", headers=as_user("teacher01")).status_code == 403
    sid = a_student(9).id
    assert client.get(f"/students?q={sid}", headers=as_user("igcsecoord")).json()[0]["id"] == sid


def test_prefill_from_current_enrolments_is_valid(db_status):
    s = a_student(9, "IGCSE")
    body = prefill(s.id, "igcsecoord")
    assert body["programme"] == s.programme and body["choices"]
    report = client.post("/selections/validate", json=body, headers=as_user("igcsecoord")).json()
    assert report["status"] == "pass"
    assert report["total_lessons"] == 50  # worked out by the backend, not the screen


def test_options_list_slots_with_courses_and_whether_they_run(db_status):
    options = client.get("/selections/options/IGCSE_A", headers=as_user("igcsecoord")).json()
    slots = {s["name"]: s for s in options["slots"]}
    assert slots["Options"]["picks"] == 2
    assert any(c["code"] == "IG-ECO" and c["runs"] for c in slots["Options"]["courses"])
    assert all(c["language"] for c in slots["Additional Language"]["courses"])
    assert options["eal"] is True
    ib = client.get("/selections/options/IBDP", headers=as_user("ibcoord")).json()
    group4 = next(s for s in ib["slots"] if s["name"] == "Group 4")
    ess = next(c for c in group4["courses"] if c["name"] == "Environmental Systems & Societies")
    assert {lvl["level"] for lvl in ess["levels"]} == {"HL", "SL"}


# ---------------------------------------------------------------- saving and approving


def test_save_and_approve_a_valid_selection(cleanup):
    s = a_student(9, "IGCSE")
    response = save(prefill(s.id, "igcsecoord"), "igcsecoord")
    assert response.status_code == 201
    rid = response.json()["id"]
    cleanup.append(rid)
    approved = client.post(f"/selections/{rid}/approve", json={}, headers=as_user("igcsecoord"))
    assert approved.status_code == 200 and approved.json()["status"] == "approved"
    with connect() as conn:
        row = conn.execute(
            "select student_id, request_id from student_selections where request_id = %s", (rid,)
        ).fetchone()
        audit = conn.execute(
            "select action, after is not null from audit_log where request_id = %s", (rid,)
        ).fetchall()
    assert row == (s.id, rid)
    assert audit == [("approve", True)]
    # It can't be approved twice.
    again = client.post(f"/selections/{rid}/approve", json={}, headers=as_user("igcsecoord"))
    assert again.status_code == 409


def test_a_hypothetical_student_cannot_be_saved(db_status):
    body = {
        "student": {"grade": 9, "residency": "SC", "mtl_status": "MTL"},
        "programme": "IGCSE_A",
        "choices": {},
    }
    assert save(body, "igcsecoord").status_code == 400


def test_a_red_selection_saves_but_cannot_be_approved(cleanup):
    s = a_student(9, "IGCSE_A")
    body = prefill(s.id, "igcsecoord") | {"choices": {"Options": ["IG-ART", "IG-MUS"]}}
    response = save(body, "igcsecoord")
    assert response.status_code == 201 and response.json()["report"]["status"] == "fail"
    cleanup.append(response.json()["id"])
    refused = client.post(
        f"/selections/{response.json()['id']}/approve", json={}, headers=as_user("igcsecoord")
    )
    assert refused.status_code == 409
    assert refused.json()["report"]["status"] == "fail"


def test_an_amber_selection_needs_a_reason_for_each_soft_rule(cleanup):
    s = a_student(11, "IBDP")
    body = prefill(s.id, "ibcoord")
    subjects = body["choices"]["Subjects"]
    sl = next(c for c in subjects if c.endswith("-SL") and f"{c[:-3]}-HL" in get_state().courses)
    body["choices"]["Subjects"] = [f"{sl[:-3]}-HL" if c == sl else c for c in subjects]  # 4 HL
    response = save(body, "ibcoord")
    rid = response.json()["id"]
    cleanup.append(rid)
    assert response.json()["report"]["status"] == "warn"
    no_reason = client.post(f"/selections/{rid}/approve", json={}, headers=as_user("ibcoord"))
    assert no_reason.status_code == 409
    approved = client.post(
        f"/selections/{rid}/approve",
        json={"reasons": {"IB_HL_SL_SPLIT": "Strong in all four; agreed with parents."}},
        headers=as_user("ibcoord"),
    )
    assert approved.status_code == 200
    with connect() as conn:
        row = conn.execute(
            "select action, override_reason from audit_log where request_id = %s", (rid,)
        ).fetchone()
    assert row
    action, reason = row
    assert action == "override" and "agreed with parents" in reason


def test_who_may_approve(cleanup):
    g9 = a_student(9, "IGCSE")
    rid = save(prefill(g9.id, "timetabler"), "timetabler").json()["id"]
    cleanup.append(rid)
    for user in ("timetabler", "ibcoord", "teacher01"):  # the timetabler approves G7-8 only
        r = client.post(f"/selections/{rid}/approve", json={}, headers=as_user(user))
        assert r.status_code == 403, user
    g8 = a_student(8)
    rid8 = save(prefill(g8.id, "timetabler"), "timetabler").json()["id"]
    cleanup.append(rid8)
    r = client.post(f"/selections/{rid8}/approve", json={}, headers=as_user("timetabler"))
    assert r.status_code == 200
