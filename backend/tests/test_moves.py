"""Day 8: set moves, the seat board and a student's timetable (seeded DB, plus hand-made
States for the set-size rules)."""

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app.config import load_config
from app.db import connect
from app.main import app
from app.moves import MoveRequest, validate_move
from app.settings import settings
from app.state import SchoolSet, get_state
from tests.factories import state, student

client = TestClient(app)
CFG = load_config(settings.config_dir)


def as_user(username):
    return {"X-Demo-User": username}


def check(sid, from_set, to_set, user="timetabler"):
    response = client.post(
        f"/students/{sid}/move/validate",
        json={"from_set": from_set, "to_set": to_set},
        headers=as_user(user),
    )
    return response


def rules_of(body):
    return {v["rule"]: v for v in body["report"]["violations"]}


def someone_in(code, residency=None):
    s = get_state()
    return next(
        sid
        for sid in s.students_of_set(code)
        if residency is None or s.students[sid].residency == residency
    )


# ---------------------------------------------------------------- the seeded school


def test_scenario_8_full_set_suggests_the_parallel_set(db_status):
    body = check(someone_in("9L2CHI-2"), "9L2CHI-2", "9L2CHI-1").json()
    assert body["report"]["status"] == "fail"
    assert rules_of(body)["SEAT_AVAILABLE"]["severity"] == "hard"
    assert [s["entities"][1] for s in body["report"]["suggestions"]] == ["9L2CHI-3"]


def test_a_valid_move_passes_and_shows_the_counts_it_produces(db_status):
    body = check(someone_in("9L2CHI-2"), "9L2CHI-2", "9L2CHI-3").json()
    assert body["report"]["status"] == "pass", body["report"]["violations"]
    sizes = {s["code"]: (s["before"], s["after"]) for s in body["sets"]}
    b2, b3 = sizes["9L2CHI-2"][0], sizes["9L2CHI-3"][0]
    assert sizes["9L2CHI-2"] == (b2, b2 - 1) and sizes["9L2CHI-3"] == (b3, b3 + 1)
    assert "9L2CHI-1" in sizes  # the parallel set, unchanged


def test_a_move_into_another_block_that_clashes_is_red(db_status):
    body = check(someone_in("9GEO-1"), "9GEO-1", "9GEO-4").json()
    clash = rules_of(body)["MOVE_NO_CLASH"]
    assert clash["severity"] == "hard" and "9GEO-4" in clash["entities"]
    # The suggested parallel sets are in the student's own block, so they can't clash.
    assert {s["entities"][1] for s in body["report"]["suggestions"]} <= {"9GEO-2", "9GEO-3"}


def test_a_change_of_course_must_pass_the_selection_rules(db_status):
    body = check(someone_in("9L2CHI-2", residency="SC"), "9L2CHI-2", "9FLSPA-1").json()
    v = rules_of(body)["MOVE_SAME_COURSE"]
    assert v["severity"] == "hard" and "LANG_MTL_SCPR" in v["message"]


def test_moving_out_of_a_small_set_needs_a_reason(db_status):
    s = get_state()
    source = next(
        x
        for x in sorted(s.sets.values(), key=lambda x: x.code)
        if x.course != "REG"
        and 0 < s.taught_size(x.code) <= x.min_size
        and any(p.code != x.code and p.block == x.block for p in s.parallel_sets(x))
    )
    target = next(
        p for p in s.parallel_sets(source) if p.code != source.code and p.block == source.block
    )
    body = check(s.students_of_set(source.code)[0], source.code, target.code).json()
    assert rules_of(body)["SET_MIN_SIZE"]["severity"] == "soft"


def test_nonsense_moves_are_400(db_status):
    sid = someone_in("9L2CHI-2")
    assert check(sid, "9L2CHI-3", "9L2CHI-1").status_code == 400  # not in the source set
    assert check(sid, "9L2CHI-2", "11ECOHL-1").status_code == 400  # another grade
    assert check(sid, "9L2CHI-2", "NOPE").status_code == 404


def test_who_may_check_and_submit_a_move(db_status):
    sid = someone_in("9L2CHI-2")
    assert check(sid, "9L2CHI-2", "9L2CHI-3", "igcsecoord").status_code == 200
    assert check(sid, "9L2CHI-2", "9L2CHI-3", "ibcoord").status_code == 403
    assert check(sid, "9L2CHI-2", "9L2CHI-3", "teacher01").status_code == 403
    response = client.post(
        f"/students/{sid}/move",
        json={"from_set": "9L2CHI-2", "to_set": "9L2CHI-3"},
        headers=as_user("igcsecoord"),
    )
    assert response.status_code == 201
    rid = response.json()["id"]
    with connect() as conn:
        row = conn.execute(
            "select type, status, payload->>'student_id' from change_requests where id = %s", (rid,)
        ).fetchone()
        conn.execute("delete from change_requests where id = %s", (rid,))
    assert row == ("set_move", "submitted", sid)
    # Submitting changes nothing: the student is still in their set.
    assert sid in get_state().students_of_set("9L2CHI-2")


def test_seat_board_lists_counts_for_everyone(db_status):
    rows = client.get("/sets?grade=9&course=IG-CHI-L2", headers=as_user("teacher01")).json()
    assert {r["code"] for r in rows} == {"9L2CHI-1", "9L2CHI-2", "9L2CHI-3"}
    full = next(r for r in rows if r["code"] == "9L2CHI-1")
    assert full["size"] == full["capacity"]
    assert "students" not in full


def test_student_timetable_is_derived_from_their_sets(db_status):
    sid = someone_in("9L2CHI-2")
    body = client.get(f"/timetable/student/{sid}", headers=as_user("igcsecoord")).json()
    lessons = [x for x in body["lessons"] if x["period"] > 0]
    assert len(lessons) == 50 and len({x["period_id"] for x in lessons}) == 50  # no clashes
    assert {x["set"] for x in body["lessons"]} == set(get_state().sets_of_student(sid))
    assert client.get(f"/timetable/student/{sid}", headers=as_user("teacher01")).status_code == 403


# ---------------------------------------------------------------- set sizes, hand-made


@pytest.fixture
def two_sets():
    base = state([student(f"S{n:04}") for n in range(1, 18)])
    a = SchoolSet("ECO-1", "IG-ECO", 9, "O1", "T001", "R1", 25, 8)
    b = SchoolSet("ECO-2", "IG-ECO", 9, "O1", "T001", "R2", 25, 8)
    enrol = {(f"S{n:04}", "ECO-1") for n in range(1, 11)} | {
        (f"S{n:04}", "ECO-2") for n in range(11, 18)
    }  # 10 and 7
    return replace(base, sets=base.sets | {"ECO-1": a, "ECO-2": b}, enrolments=frozenset(enrol))


def rules_for(st, sid, src, dst):
    report = validate_move(st, CFG, sid, MoveRequest(from_set=src, to_set=dst))["report"]
    return {v.rule for v in report.violations}


def test_set_balance_flags_only_a_move_that_widens_the_gap(two_sets):
    assert "SET_BALANCE" in rules_for(two_sets, "S0011", "ECO-2", "ECO-1")  # 11 v 6: gap 5
    assert "SET_BALANCE" not in rules_for(two_sets, "S0001", "ECO-1", "ECO-2")  # 9 v 8


def test_set_min_size_counts_a_joint_pair_as_one_class(two_sets):
    joint = replace(two_sets, joint=frozenset({frozenset({"ECO-1", "ECO-2"})}))
    assert "SET_MIN_SIZE" not in rules_for(joint, "S0011", "ECO-2", "ECO-1")  # 17 taught together


def test_set_min_size_uses_the_sets_own_minimum(two_sets):
    assert "SET_MIN_SIZE" in rules_for(two_sets, "S0011", "ECO-2", "ECO-1")  # 7 -> 6, min 8
    assert "SET_MIN_SIZE" not in rules_for(two_sets, "S0001", "ECO-1", "ECO-2")  # 10 -> 9
