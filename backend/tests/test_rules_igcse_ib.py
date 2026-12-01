"""Day 6 IGCSE and IB rules: a pass and a fail case each, on a hand-made State."""

from app.config import load_config
from app.engine import validate_selection
from app.selections import Profile, SelectionRequest
from app.settings import settings
from tests.factories import state, student

CFG = load_config(settings.config_dir)
SC_CHINESE = {"residency": "SC", "mtl_status": "MTL", "home_language": "Chinese"}


def check(programme, choices, grade=9, **profile):
    who = Profile.model_validate({"grade": grade} | SC_CHINESE | profile)
    request = SelectionRequest(student=who, programme=programme, choices=choices)
    report = validate_selection(state([student()]), CFG, request)
    return report, {v.rule: v for v in report.violations}


def igcse(options, programme="IGCSE_A", **extra):
    return check(programme, {"Additional Language": "IG-CHI-L2", "Options": list(options)} | extra)


# ---------------------------------------------------------------- IGCSE


def test_valid_igcse_pathways_pass():
    assert igcse(["IG-ECO", "IG-ART"])[0].status == "pass"
    assert igcse(["IG-ECO", "IG-ART", "IG-MUS"], programme="IGCSE_B")[0].status == "pass"


def test_igcse_option_count():
    _, found = igcse(["IG-ECO"])
    assert found["IGCSE_OPTION_COUNT"].severity == "hard"
    _, found = igcse(["IG-ECO", "IG-ART"], programme="IGCSE_B")
    assert "IGCSE_OPTION_COUNT" in found


def test_igcse_opt1_humanity_scenario_4():
    """Scenario 4: a Pathway A student picks Art and Music."""
    report, found = igcse(["IG-ART", "IG-MUS"])
    assert report.status == "fail" and found["IGCSE_OPT1_HUMANITY"].severity == "hard"


def test_igcse_opt1_humanity_is_order_independent():
    assert igcse(["IG-ART", "IG-HIS"])[0].status == "pass"  # decision of 1 Dec 2026


def test_igcse_opt_allowed():
    _, found = igcse(["IG-ECO", "FC-ART"])  # an FC course isn't an IGCSE option
    assert "FC-ART" in found["IGCSE_OPT_ALLOWED"].entities


def test_igcse_no_duplicate():
    _, found = igcse(["IG-ECO", "IG-ECO"])
    assert found["IGCSE_NO_DUPLICATE"].severity == "hard"


def test_igcse_pathway_science():
    _, found = igcse(["IG-ECO", "IG-ART"], Science="IG-COS")  # Co-ordinated on Pathway A
    assert "IG-COS" in found["IGCSE_PATHWAY_SCIENCE"].entities
    _, found = igcse(["IG-ECO", "IG-ART", "IG-MUS"], programme="IGCSE_B", Science="IG-BIO")
    assert "IG-BIO" in found["IGCSE_PATHWAY_SCIENCE"].entities


# ---------------------------------------------------------------- IB

GOOD_IB = ["IB-ENGLIT-SL", "IB-CHIB-SL", "IB-ECO-HL", "IB-BIO-HL", "IB-MAA-HL", "IB-VA-SL"]


def ib(subjects, **profile):
    return check("IBDP", {"Subjects": list(subjects)}, grade=11, **profile)


def swap(old, new):
    return [new if s == old else s for s in GOOD_IB]


def test_valid_ib_combination_passes():
    report, found = ib(GOOD_IB)
    assert report.status == "pass", found


def test_ib_six_subjects():
    _, found = ib(GOOD_IB[:5])
    assert found["IB_SIX_SUBJECTS"].severity == "hard"


def test_ib_hl_sl_split():
    _, found = ib(swap("IB-ECO-HL", "IB-ECO-SL"))  # 2 HL + 4 SL
    assert found["IB_HL_SL_SPLIT"].severity == "hard"
    report, found = ib(swap("IB-ENGLIT-SL", "IB-ENGLIT-HL"))  # 4 HL + 2 SL: allowed with override
    assert found["IB_HL_SL_SPLIT"].severity == "soft" and report.status == "warn"
    assert "SEL_TOTAL_50" not in found  # the 4th HL's extra lessons replace study periods


def test_ib_groups_1_to_5_scenario_5():
    """Scenario 5: Physics, Chemistry, Biology, English, Maths, Economics: no Group 2."""
    subjects = ["IB-PHY-HL", "IB-CHE-HL", "IB-BIO-HL", "IB-ENGLIT-SL", "IB-MAA-SL", "IB-ECO-SL"]
    report, found = ib(subjects)
    assert report.status == "fail"
    assert "Group 2" in found["IB_GROUPS_1_TO_5"].message


def test_ess_counts_for_group_3_or_4():
    no_science = ["IB-ENGLIT-SL", "IB-CHIB-SL", "IB-ECO-HL", "IB-ESS-HL", "IB-MAA-HL", "IB-VA-SL"]
    assert ib(no_science)[0].status == "pass"  # ESS fills Group 4


def test_ib_sixth_subject():
    two_maths = swap("IB-VA-SL", "IB-MAI-SL")  # a second Group 5 subject
    _, found = ib(two_maths)
    assert found["IB_SIXTH_SUBJECT"].severity == "hard"
    assert ib(swap("IB-VA-SL", "IB-PSY-SL"))[0].status == "pass"  # second Group 3 is fine


def test_ib_level_offered():
    _, found = ib(swap("IB-MAA-HL", "IB-MAI-HL"))  # Maths AI is SL only
    assert "SL only" in found["IB_LEVEL_OFFERED"].message
    assert list(found) == ["IB_LEVEL_OFFERED"]  # one clear message, no knock-on errors


def test_ib_ab_initio_prior():
    spanish_home = {
        "residency": "International",
        "mtl_status": "Not applicable",
        "home_language": "Spanish",
    }
    report, found = ib(swap("IB-CHIB-SL", "IB-SPAAI-SL"), **spanish_home)
    assert found["IB_AB_INITIO_PRIOR"].severity == "soft" and report.status == "warn"


def test_ib_same_language_twice():
    _, found = ib(swap("IB-ENGLIT-SL", "IB-CHILL-HL"))  # Chinese A and Chinese B
    assert found["IB_SAME_LANG_TWICE"].severity == "hard"
