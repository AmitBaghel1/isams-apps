"""The nine named demo scenarios (BEHAVIOUR.md section 7), run against the seeded school.

Each checks the exact result in section 7 and, where the change can be applied, the outcome:
which lessons, rooms and enrolments actually changed (regression rule, day 12b). Scenarios
1-3 and 7-9 go through the API, as the screens do.
"""

from fastapi.testclient import TestClient

from app.config import load_config
from app.engine import validate_selection
from app.main import app
from app.selections import SelectionRequest
from app.settings import settings
from app.state import get_state

CFG = load_config(settings.config_dir)
SC = {"residency": "SC", "mtl_status": "MTL", "home_language": "Chinese"}


def run(programme, choices, grade):
    request = SelectionRequest.model_validate(
        {"student": {"grade": grade} | SC, "programme": programme, "choices": choices}
    )
    report = validate_selection(get_state(), CFG, request)
    return report, {v.rule: v for v in report.violations}


def test_scenario_4_igcse_invalid_choice(db_status):
    report, found = run(
        "IGCSE_A", {"Additional Language": "IG-CHI-L2", "Options": ["IG-ART", "IG-MUS"]}, 9
    )
    assert report.status == "fail" and found["IGCSE_OPT1_HUMANITY"].severity == "hard"


def test_scenario_5_ib_missing_group(db_status):
    subjects = ["IB-PHY-HL", "IB-CHE-HL", "IB-BIO-HL", "IB-ENGLIT-SL", "IB-MAA-SL", "IB-ECO-SL"]
    report, found = run("IBDP", {"Subjects": subjects}, 11)
    assert report.status == "fail" and found["IB_GROUPS_1_TO_5"].severity == "hard"


def test_scenario_6_sc_student_without_mtl(db_status):
    report, found = run(
        "IGCSE_A", {"Additional Language": "IG-SPA-FL", "Options": ["IG-ECO", "IG-ART"]}, 9
    )
    assert report.status == "fail" and found["LANG_MTL_SCPR"].severity == "hard"


# ---------------------------------------------------------------- through the API

client = TestClient(app)


def call(method, path, user="timetabler", **kw):
    return client.request(method, path, headers={"X-Demo-User": user}, **kw)


def validate(change, user):
    found = call("POST", "/requests/validate", user, json={"changes": [change]})
    assert found.status_code == 200, found.text
    return found.json()


def submit(change, user) -> str:
    saved = call("POST", "/requests", user, json={"changes": [change]})
    assert saved.status_code == 201, saved.text
    return saved.json()["id"]


def rules(report) -> dict:
    return {v["rule"]: v for v in report["violations"]}


def test_scenario_1_booked_lab_is_red_with_3_free_labs(restore):
    change = {"type": "room_change", "set": "9CHE-1", "period": "B-MON-P2", "room": "L02"}
    report = validate(change, "teacher01")
    assert report["status"] == "fail" and rules(report)["ROOM_FREE"]["severity"] == "hard"
    state = get_state()
    booked = {x.room for x in state.lessons_at("B-MON-P2")}
    labs = [s["entities"][0] for s in report["suggestions"]]
    assert len(labs) == 3
    assert all(state.rooms[r].type == "Science Lab" and r not in booked for r in labs)

    # Outcome: the first suggestion passes, and approving it moves only that lesson.
    rid = submit(change | {"room": labs[0]}, "teacher01")
    assert call("POST", f"/requests/{rid}/approve").status_code == 200
    after = get_state()
    assert after.lesson("9CHE-1", "B-MON-P2").room == labs[0]
    changed = set(after.lessons) - set(state.lessons)
    assert [(x.set_code, x.period) for x in changed] == [("9CHE-1", "B-MON-P2")]


def test_scenario_2_names_the_4_students_with_physics(db_status):
    change = {
        "type": "lesson_move",
        "set": "11ECOHL-1",
        "period": "A-TUE-P5",
        "to_period": "A-WED-P4",
    }
    report = validate(change, "teacher02")
    assert report["status"] == "fail"
    clash = rules(report)["STUDENTS_FREE"]
    assert clash["severity"] == "hard"
    state = get_state()
    named = [e for e in clash["entities"] if e in state.students]
    assert len(named) == 4
    both = set(state.students_of_set("11ECOHL-1")) & set(state.students_of_set("11PHYHL-2"))
    assert set(named) == both  # the evidence names exactly the students who clash
    assert {"11PHYHL-2", "A-WED-P4"} <= set(clash["entities"])


SCENARIO_3 = {
    "type": "lesson_swap",
    "a": {"set": "7GEO-2", "period": "A-TUE-P3"},
    "b": {"set": "7HIS-2", "period": "A-TUE-P5"},
}


def test_scenario_3_a_teachers_swap_is_green_and_trades_the_slots(restore):
    assert validate(SCENARIO_3, "teacher03")["status"] == "pass"
    before = get_state()
    geo, his = before.lesson("7GEO-2", "A-TUE-P3"), before.lesson("7HIS-2", "A-TUE-P5")
    rid = submit(SCENARIO_3, "teacher03")
    assert call("POST", f"/requests/{rid}/approve").status_code == 200
    after = get_state()
    new_geo, new_his = after.lesson("7GEO-2", "A-TUE-P5"), after.lesson("7HIS-2", "A-TUE-P3")
    assert (new_geo.room, new_his.room) == (his.room, geo.room)
    assert (new_geo.teacher, new_his.teacher) == (geo.teacher, his.teacher)
    assert len(after.lessons) == len(before.lessons)
    assert set(before.lessons) - set(after.lessons) == {geo, his}


def test_scenario_7_korean_ib_student_gets_ranked_clash_free_options(db_status):
    profile = {
        "grade": 11,
        "residency": "International",
        "mtl_status": "Not applicable",
        "home_language": "Korean",
    }
    subjects = ["IB-ENGLIT-SL", "IB-KORB-SL", "IB-ECO-HL", "IB-CHE-HL", "IB-MAA-SL", "IB-BIO-HL"]
    body = {"student": profile, "programme": "IBDP", "choices": {"Subjects": subjects}}
    results = call("POST", "/placement/search", json=body).json()["results"]
    assert results and [r["rank"] for r in results] == list(range(1, len(results) + 1))
    for r in results:
        assert r["report"]["status"] == "pass"
        assert any(s["code"].startswith("11KORB") for s in r["sets"])
        periods = [x["period_id"] for x in r["lessons"] if x["period"] > 0]
        assert len(periods) == 50 and len(set(periods)) == 50  # clash-free


def test_scenario_8_full_set_is_red_and_the_parallel_set_works(restore):
    state = get_state()
    sid = state.students_of_set("9L2CHI-2")[0]
    body = call(
        "POST",
        f"/students/{sid}/move/validate",
        json={"from_set": "9L2CHI-2", "to_set": "9L2CHI-1"},
    ).json()
    assert body["report"]["status"] == "fail"
    assert rules(body["report"])["SEAT_AVAILABLE"]["severity"] == "hard"
    (suggested,) = [s["entities"][1] for s in body["report"]["suggestions"]]
    assert suggested == "9L2CHI-3"

    # Outcome: moving to the suggestion and approving it changes exactly one enrolment.
    move = {"from_set": "9L2CHI-2", "to_set": suggested}
    saved = call("POST", f"/students/{sid}/move", json=move)
    assert saved.status_code == 201 and saved.json()["report"]["status"] == "pass"
    assert call("POST", f"/requests/{saved.json()['id']}/approve").status_code == 200
    after = get_state()
    assert after.enrolments ^ state.enrolments == {(sid, "9L2CHI-2"), (sid, suggested)}
    assert after.size(suggested) == state.size(suggested) + 1


def test_scenario_9_green_alone_red_together_and_only_one_applies(restore):
    a, b = (
        submit(
            {"type": "room_change", "set": code, "period": "B-MON-P2", "room": "L18"}, "timetabler"
        )
        for code in ("9CHE-1", "8SCI-1")
    )
    found = call("POST", "/requests/batch/validate", json={"ids": [a, b]}).json()
    first, second = found["requests"]
    assert (first["alone"]["status"], second["alone"]["status"]) == ("pass", "pass")
    assert second["together"]["status"] == "fail"
    assert rules(second["together"])["BATCH_CONFLICT"]["entities"] == [a, b]

    # Outcome: approving one makes the other red, so L18 is never double-booked.
    assert call("POST", f"/requests/{a}/approve").status_code == 200
    assert call("POST", f"/requests/{b}/approve").status_code == 409
    in_l18 = [x.set_code for x in get_state().lessons_at("B-MON-P2") if x.room == "L18"]
    assert in_l18 == ["9CHE-1"]
