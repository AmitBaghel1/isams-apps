"""The named demo scenarios (BEHAVIOUR.md section 7), run against the seeded school.

Scenarios 4, 5 and 6 so far; the others join as their tickets land.
"""

from app.config import load_config
from app.engine import validate_selection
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
