"""POST /selections/validate against the seeded synthetic school."""

import pytest
from fastapi.testclient import TestClient

from app.config import load_config
from app.engine import validate_selection
from app.main import app
from app.selections import SelectionRequest
from app.settings import settings
from app.state import get_state

CFG = load_config(settings.config_dir)


@pytest.fixture
def client():
    return TestClient(app)


SCENARIO_6 = {
    "student": {"grade": 9, "residency": "SC", "mtl_status": "MTL", "home_language": "Chinese"},
    "programme": "IGCSE_A",
    "choices": {"Additional Language": "IG-SPA-FL", "Options": ["IG-ECO", "IG-ART"]},
}


def test_scenario_6_through_the_api(client, db_status):
    response = client.post(
        "/selections/validate", json=SCENARIO_6, headers={"X-Demo-User": "igcsecoord"}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "fail"
    assert body["snapshot_version"] == 1
    rule = next(v for v in body["violations"] if v["rule"] == "LANG_MTL_SCPR")
    assert rule["severity"] == "hard" and rule["entities"]


def test_scope_is_enforced(client, db_status):
    assert (
        client.post(
            "/selections/validate", json=SCENARIO_6, headers={"X-Demo-User": "ibcoord"}
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/selections/validate", json=SCENARIO_6, headers={"X-Demo-User": "teacher01"}
        ).status_code
        == 403
    )
    assert client.post("/selections/validate", json=SCENARIO_6).status_code == 401


def test_unknown_student_is_404(client, db_status):
    request = {k: v for k, v in SCENARIO_6.items() if k != "student"} | {"student_id": "S9999"}
    response = client.post(
        "/selections/validate", json=request, headers={"X-Demo-User": "timetabler"}
    )
    assert response.status_code == 404


def choices_from_enrolments(state, cfg, sid):
    """Turn a seeded student's sets back into the choices they made."""
    s = state.students[sid]
    programme = cfg.curriculum.programmes[s.programme]
    fixed = {c.name for c in programme.components if not c.options}
    language_slot = next(
        (c.name for c in programme.components if c.name in ("Language", "Additional Language")),
        None,
    )
    arts = next((c.options for c in programme.components if c.name == "The Arts"), [])
    choices: dict = {}
    for code in state.sets_of_student(sid):
        course = state.courses[state.sets[code].course]
        if course.code == "REG" or course.name in fixed:
            continue
        if course.name == "EAL":
            choices["EAL"] = True
        elif course.language and language_slot:
            choices[language_slot] = course.code
        elif course.name in (arts or []):
            choices["The Arts"] = course.code
        else:
            choices.setdefault("Subjects", []).append(course.code)
    return choices


def test_every_seeded_student_passes_the_day_5_rules(db_status):
    state = get_state()
    failures = []
    for sid, s in state.students.items():
        request = SelectionRequest(
            student_id=sid, programme=s.programme, choices=choices_from_enrolments(state, CFG, sid)
        )
        report = validate_selection(state, CFG, request)
        if report.status != "pass":
            failures.append(
                (sid, [(v.rule, v.message) for v in report.violations if v.severity != "info"])
            )
    assert failures == [], failures[:5]
