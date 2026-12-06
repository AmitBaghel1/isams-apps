"""Day 9: placement for new students and Find sets for approved selections (seeded DB)."""

import time
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app.config import load_config
from app.db import connect
from app.main import app
from app.placement import required_courses
from app.selection_store import choices_from_enrolments
from app.selections import SelectionRequest
from app.settings import settings
from app.state import get_state

client = TestClient(app)
CFG = load_config(settings.config_dir)
KOREAN = {
    "grade": 11,
    "residency": "International",
    "mtl_status": "Not applicable",
    "home_language": "Korean",
}
IB = ["IB-ENGLIT-SL", "IB-KORB-SL", "IB-ECO-HL", "IB-CHE-HL", "IB-MAA-SL", "IB-BIO-HL"]


def as_user(username):
    return {"X-Demo-User": username}


def place(profile, programme, choices, user="timetabler"):
    body = {"student": profile, "programme": programme, "choices": choices}
    return client.post("/placement/search", json=body, headers=as_user(user))


@pytest.fixture
def cleanup(db_status):
    made: list[str] = []
    yield made
    with connect() as conn:
        conn.execute("delete from student_selections where request_id = any(%s)", (made,))
        conn.execute("delete from audit_log where request_id = any(%s)", (made,))
        conn.execute("delete from change_requests where id = any(%s)", (made,))


def test_required_courses_are_every_students_actual_courses(db_status):
    state = get_state()
    for s in state.students.values():
        choices = choices_from_enrolments(state, CFG, s.id)
        request = SelectionRequest(student_id=s.id, programme=s.programme, choices=choices)
        have = {state.sets[c].course for c in state.sets_of_student(s.id)}
        assert required_courses(state, CFG, request) == have, s.id


def test_scenario_7_korean_ib_student_gets_ranked_options_fast(db_status):
    started = time.perf_counter()
    body = place(KOREAN, "IBDP", {"Subjects": IB}).json()
    assert time.perf_counter() - started < 2
    results = body["results"]
    assert 1 <= len(results) <= 10 and [r["rank"] for r in results] == list(
        range(1, len(results) + 1)
    )
    for r in results:
        codes = [s["code"] for s in r["sets"]]
        assert any(c.startswith("11KORB") for c in codes)  # Korean in Group 2
        assert r["report"]["status"] == "pass"
        assert len([x for x in r["lessons"] if x["period"] > 0]) == 50


def test_each_option_revalidates_green_when_saved(cleanup):
    top = place(KOREAN, "IBDP", {"Subjects": IB}).json()["results"][0]
    body = {
        "request": {"student": KOREAN, "programme": "IBDP", "choices": {"Subjects": IB}},
        "sets": [s["code"] for s in top["sets"]],
    }
    saved = client.post("/placement", json=body, headers=as_user("ibcoord"))
    assert saved.status_code == 201
    cleanup.append(saved.json()["id"])
    assert saved.json()["report"]["status"] == "pass"
    with connect() as conn:
        row = conn.execute(
            "select type, status from change_requests where id = %s", (saved.json()["id"],)
        ).fetchone()
    assert row == ("new_student", "submitted")


def test_korean_in_group_1_has_no_set_this_year(db_status):
    subjects = ["IB-KORLL-HL", *IB[2:], "IB-SPAAI-SL"]
    body = place(KOREAN, "IBDP", {"Subjects": subjects}).json()
    assert "IB-KORLL-HL" in body["no_set"] and body["results"] == []


def test_new_student_joins_a_whole_form_and_band(db_status):
    state = get_state()
    g9 = place(
        {"grade": 9, "residency": "SC", "mtl_status": "MTL", "home_language": "Chinese"},
        "IGCSE_A",
        {"Additional Language": "IG-CHI-L2", "Options": ["IG-GEO", "IG-MUS"]},
    )
    for r in g9.json()["results"]:
        codes = {s["code"] for s in r["sets"]}
        form = next(c for c in codes if c.startswith("9REG-"))
        n = form.removeprefix("9REG-")
        assert {f"9MAT-{n}", f"9FPW-{n}", f"9PEC-{n}"} <= codes  # the form's class sets
        assert r["report"]["status"] == "pass"
    g7 = place(
        {"grade": 7, "residency": "SC", "mtl_status": "MTL", "home_language": "Chinese"},
        "G78",
        {"Language": "G78-CHI-L2"},
    ).json()
    assert g7["results"]
    for r in g7["results"]:
        banded = {s["code"] for s in r["sets"] if state.sets[s["code"]].block is None}
        banded -= {c for c in banded if c.startswith("7REG-")}
        suffixes = {c.rsplit("-", 1)[1] for c in banded}
        assert len(suffixes) == 1, banded  # one band's sets


def test_a_failing_selection_is_not_placed(db_status):
    body = place(
        KOREAN | {"grade": 9, "residency": "SC"},
        "IGCSE_A",
        {"Additional Language": "IG-SPA-FL", "Options": ["IG-ECO", "IG-ART"]},
    ).json()
    assert body["report"]["status"] == "fail" and body["results"] == []


def test_who_may_place(db_status):
    assert place(KOREAN, "IBDP", {"Subjects": IB}, "igcsecoord").status_code == 403
    assert place(KOREAN, "IBDP", {"Subjects": IB}, "teacher01").status_code == 403
    assert place(KOREAN, "IBDP", {"Subjects": IB}, "ibcoord").status_code == 200


def test_find_sets_moves_only_the_changed_course(cleanup):
    state = get_state()
    sid = next(
        s.id
        for s in sorted(state.students.values(), key=lambda s: s.id)
        if s.programme == "IGCSE_A"
        and not any(state.sets[c].course == "IG-ART" for c in state.sets_of_student(s.id))
        and any(state.sets[c].block == "G9-O2" for c in state.sets_of_student(s.id))
    )
    old = next(c for c in state.sets_of_student(sid) if state.sets[c].block == "G9-O2")
    choices = choices_from_enrolments(state, CFG, sid)
    choices["Options"] = [
        "IG-ART" if c == state.sets[old].course else c for c in choices["Options"]
    ]
    body = {"student_id": sid, "programme": "IGCSE_A", "choices": choices}
    rid = client.post("/selections", json=body, headers=as_user("igcsecoord")).json()["id"]
    cleanup.append(rid)
    approved = client.post(f"/selections/{rid}/approve", json={}, headers=as_user("igcsecoord"))
    assert approved.status_code == 200
    pre = client.get(f"/students/{sid}/selection", headers=as_user("igcsecoord")).json()
    assert pre["differs"] is True

    found = client.post(f"/students/{sid}/find-sets", headers=as_user("igcsecoord")).json()
    top = found["results"][0]
    joining = [s["code"] for s in top["sets"] if s["joining"]]
    assert len(joining) == 1 and joining[0].startswith("9ART-")

    applied = client.post(
        f"/students/{sid}/find-sets/apply",
        json={"sets": [s["code"] for s in top["sets"]]},
        headers=as_user("igcsecoord"),
    )
    assert applied.status_code == 201
    (move,) = applied.json()["requests"]
    cleanup.append(move["id"])
    assert (move["from_set"], move["to_set"]) == (old, joining[0])
    assert move["report"]["status"] in ("pass", "warn")


def test_unexamined_core_courses_with_no_sets_are_untimetabled(db_status):
    """Owner, 6 Dec 2026: the real timetable has no IB PE or study sets; those periods are
    free, so placement doesn't need a set for them. Examined courses still always do."""
    state = get_state()
    request = SelectionRequest.model_validate(
        {"student": KOREAN, "programme": "IBDP", "choices": {"Subjects": IB}}
    )
    assert {"IB-PE", "IB-STU", "IB-TOK"} <= required_courses(state, CFG, request)
    gone = ("IB-PE", "IB-STU", "IB-ECO-HL")
    without = replace(state, sets={k: s for k, s in state.sets.items() if s.course not in gone})
    required = required_courses(without, CFG, request)
    assert not {"IB-PE", "IB-STU"} & required
    assert {"IB-TOK", "IB-ECO-HL"} <= required  # TOK has sets; Economics is examined
