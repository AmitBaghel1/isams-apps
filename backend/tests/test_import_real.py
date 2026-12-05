"""The class-list half of the real-data import (Day 4c), on a tiny made-up class list."""

import csv
from pathlib import Path

import pytest

from app.config import load_config
from app.settings import settings
from seed.generate import build_courses
from seed.import_real import NotPrivate, build_from_class_list, private_file

COURSES = build_courses(load_config(settings.config_dir))

# Made-up IDs and initials: cells are grade/set/group/teacher, as in the iSAMS export.
ROWS = [
    ["R-111", "G08/08MathsP/08P/AAA", "G08/08L2ChiP/08P/BBB", "G08/08RegXY1/08P/CCC"],
    ["R-222", "G08/08MathsP/08P/AAA", "G08/08FLSpaQ/08Q/DDD"],
    ["R-333", "G09/09CoBioS/09MG1/EEE", "G09/09CoSkillQ/09MG1/FFF", "G09/09PEMG1/09MG1/GGG"],
    ["R-444", "G09/09PhysX/09MG1/EEE", "G09/09FPWBE1/09BE1/HHH"],
    ["R-555", "G11/11HHistP/G11/III", "G11/11SJpnAbP/G11/JJJ", "G11/11HEngQ/G11/KKK"],
    ["R-666", "G11/11HHistP/G11/LLL"],
]


def build(tmp_path: Path):
    path = tmp_path / "class_lists.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["SchoolID", "Set Code1", "Set Code2", "Set Code3"])
        w.writerows(ROWS)
    return build_from_class_list(path, COURSES)


def test_no_real_student_id_reaches_the_school(tmp_path):
    school = build(tmp_path)
    ids = {s.id for s in school.students} | {e[0] for e in school.enrolments}
    assert not ids & {r[0] for r in ROWS}
    assert all(i.startswith("S") for i in ids)
    assert "R-111" not in repr(school)


def test_sets_keep_real_codes_courses_and_teachers(tmp_path):
    sets = {s.code: s for s in build(tmp_path).sets}
    assert sets["08MathsP"].course_code == "G78-MAT"
    assert sets["08MathsP"].teacher == "AAA"
    assert sets["08L2ChiP"].course_code == "G78-CHI-L2"
    assert sets["09CoBioS"].course_code == "IG-COS"
    assert sets["09PEMG1"].course_code == "IG-PEC"
    assert sets["09FPWBE1"].course_code == "IG-FPW"
    assert sets["11HHistP"].course_code == "IB-HIS-HL"
    assert sets["08RegXY1"].course_code == "REG"


def test_students_get_programme_pathway_band_and_tutor_group(tmp_path):
    school = build(tmp_path)
    sets_of = {}
    for sid, code in school.enrolments:
        sets_of.setdefault(sid, set()).add(code)
    by_sets = {
        frozenset(v): next(s for s in school.students if s.id == k) for k, v in sets_of.items()
    }
    first = by_sets[frozenset({"08MathsP", "08L2ChiP", "08RegXY1"})]
    assert (first.programme, first.band, first.tutor_group) == ("G78", "P", "08RegXY1")
    assert (first.residency, first.mtl_status) == ("SC", "MTL")  # takes an MTL language
    assert by_sets[frozenset({"09CoBioS", "09CoSkillQ", "09PEMG1"})].pathway == "B"
    assert by_sets[frozenset({"09PhysX", "09FPWBE1"})].pathway == "A"
    assert by_sets[frozenset({"11HHistP"})].programme == "IBDP"


def test_grade_7_mirrors_grade_8(tmp_path):
    school = build(tmp_path)
    g7 = {s.code: s for s in school.sets if s.grade == 7}
    assert set(g7) == {"07MathsP", "07L2ChiP", "07RegXY1", "07FLSpaQ"}
    assert g7["07MathsP"].course_code == "G78-MAT"
    assert g7["07MathsP"].teacher is None  # comes from the timetable export
    assert sum(s.grade == 7 for s in school.students) == 2
    g7_ids = {s.id for s in school.students if s.grade == 7}
    assert {c for sid, c in school.enrolments if sid in g7_ids} == set(g7)


def test_report_lists_guesses_unmapped_support_and_shared_sets(tmp_path):
    report = build(tmp_path).report
    assert report["unmapped"] == {"11SJpnAb": 1}  # no Japanese ab initio in the curriculum
    assert report["support"] == {"09CoSkill": 1}
    assert "11HEng" in report["guessed"]
    assert report["sets_with_several_teachers"] == 1  # 11HHistP: III and LLL
    assert report["students"] == {7: 2, 8: 2, 9: 2, 11: 2}


def test_only_reads_files_in_data_private(tmp_path):
    with pytest.raises(NotPrivate):
        private_file(tmp_path / "class_lists.csv")
