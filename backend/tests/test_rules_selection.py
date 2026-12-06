"""Day 5 selection rules: one pass and one fail case each, on a hand-made State."""

import pytest

from app.config import load_config
from app.engine import validate_selection
from app.selections import Profile, SelectionRequest
from app.settings import settings
from tests.factories import state, student

CFG = load_config(settings.config_dir)


def check(**request):
    report = validate_selection(state([student()]), CFG, SelectionRequest(**request))
    return report, {v.rule: v for v in report.violations}


def igcse(language="IG-CHI-L2", options=("IG-ECO", "IG-ART"), **profile):
    who = Profile.model_validate(
        {"grade": 9, "residency": "SC", "mtl_status": "MTL", "home_language": "Chinese"} | profile
    )
    return {
        "student": who,
        "programme": "IGCSE_A",
        "choices": {"Additional Language": language, "Options": list(options)},
    }


def test_a_valid_igcse_choice_passes():
    report, found = check(**igcse())
    assert report.status == "pass", found


def test_sel_total_50():
    _, found = check(**igcse(options=("IG-ECO", "IG-ART", "IG-MUS")))  # 3 options on Pathway A
    v = found["SEL_TOTAL_50"]
    assert v.severity == "hard" and "55" in v.message


def test_sel_one_language():
    _, found = check(**igcse(language=None))
    assert found["SEL_ONE_LANGUAGE"].severity == "hard"
    _, found = check(**igcse(language=["IG-CHI-L2", "IG-SPA-FL"]))
    assert "SEL_ONE_LANGUAGE" in found


def test_sel_course_runs():
    _, found = check(**igcse(options=("IG-GEO", "IG-ART")))  # Geography has no set
    assert "IG-GEO" in found["SEL_COURSE_RUNS"].entities
    _, found = check(**igcse(options=("IG-NOPE", "IG-ART")))
    assert "IG-NOPE" in found["SEL_COURSE_RUNS"].entities


def test_lang_mtl_scpr_scenario_6():
    """Scenario 6: an SC student whose only language is Spanish."""
    report, found = check(**igcse(language="IG-SPA-FL"))
    assert report.status == "fail"
    assert found["LANG_MTL_SCPR"].severity == "hard"


def test_lang_mtl_scpr_accepts_malay_in_the_combined_set_and_approved_in_lieu():
    report, _ = check(**igcse(language="IG-INM-L2", home_language="Malay"))
    assert report.status == "pass"
    report, _ = check(
        **igcse(language="IG-HIN-L2", mtl_status="MTL-in-lieu", home_language="Hindi")
    )
    assert report.status == "pass"
    _, found = check(**igcse(language="IG-HIN-L2", home_language="Hindi"))  # not in-lieu
    assert "LANG_MTL_SCPR" in found


def test_lang_mtl_scpr_does_not_apply_to_international_students():
    report, _ = check(
        **igcse(
            language="IG-SPA-FL",
            residency="International",
            mtl_status="Not applicable",
            home_language="English",
        )
    )
    assert report.status == "pass"


def test_lang_home_eligible_and_fee_flag():
    eligible = {
        "residency": "International",
        "mtl_status": "Not applicable",
        "home_language": "French",
    }
    report, found = check(**igcse(language="IG-FRE-L1", **eligible))
    assert report.status == "pass" and found["LANG_FEE_FLAG"].severity == "info"
    _, found = check(
        **igcse(
            language="IG-FRE-L1",
            residency="International",
            mtl_status="Not applicable",
            home_language="Spanish",
        )
    )
    assert found["LANG_HOME_ELIGIBLE"].severity == "hard"


def fc(arts, **profile):
    who = Profile.model_validate(
        {
            "grade": 10,
            "residency": "International",
            "mtl_status": "Not applicable",
            "home_language": "English",
        }
        | profile
    )
    return {
        "student": who,
        "programme": "FC",
        "choices": {"Additional Language": "FC-CHI-L2", "The Arts": arts},
    }


def test_fc_one_art():
    report, _ = check(**fc("FC-ART"))
    assert report.status == "pass"
    _, found = check(**fc(["FC-ART", "FC-MUS"]))
    assert found["FC_ONE_ART"].severity == "hard"


def test_fc_scpr_lang_exam_is_info_only():
    report, found = check(**fc("FC-ART", residency="PR", mtl_status="MTL", home_language="Chinese"))
    assert found["FC_SCPR_LANG_EXAM"].severity == "info"
    assert report.status == "pass"


def test_eal_replaces():
    request = igcse() | {"choices": igcse()["choices"] | {"EAL": True}}
    report, _ = check(**request)
    assert report.status == "pass"  # EAL (7) in place of English (7)
    request = fc("FC-ART") | {"choices": fc("FC-ART")["choices"] | {"EAL": True}}
    _, found = check(**request)
    assert "EAL_REPLACES" not in found  # FC has EAL since 6 Dec 2026 (real set 10FCEA)
    ib = fc("FC-ART") | {"programme": "IBDP", "choices": {"Subjects": [], "EAL": True}}
    ib["student"] = ib["student"].model_copy(update={"grade": 11})
    _, found = check(**ib)
    assert found["EAL_REPLACES"].severity == "hard"  # IBDP has no EAL


def test_existing_student_is_read_from_the_state():
    report = validate_selection(
        state([student(residency="SC", home="Chinese")]),
        CFG,
        SelectionRequest(
            student_id="S0001",
            programme="IGCSE_A",
            choices={"Additional Language": "IG-SPA-FL", "Options": ["IG-ECO", "IG-ART"]},
        ),
    )
    assert "S0001" in report.violations[0].entities


def test_request_needs_exactly_one_of_student_id_or_student():
    with pytest.raises(ValueError):
        SelectionRequest(programme="IGCSE_A", choices={})
