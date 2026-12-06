"""The class-list half of the real-data import (Day 4c), on a tiny made-up class list."""

import csv
from pathlib import Path

import pytest

from app.config import load_config
from app.settings import settings
from seed.generate import build_courses
from seed.import_real import (
    NO_ROOM,
    NotPrivate,
    build_from_class_list,
    private_file,
    read_timetable,
    school_tables,
)

CONFIG = load_config(settings.config_dir)
COURSES = build_courses(CONFIG)

# Made-up IDs and initials: cells are grade/set/group/teacher, as in the iSAMS export.
ROWS = [
    ["R-111", "G08/08MathsP/08P/AAA", "G08/08L2ChiP/08P/BBB", "G08/08RegXY1/08P/CCC"],
    ["R-222", "G08/08MathsP/08P/AAA", "G08/08FLSpaQ/08Q/DDD"],
    ["R-333", "G09/09CoBioS/09MG1/EEE", "G09/09CoSkillQ/09MG1/FFF", "G09/09PEMG1/09MG1/GGG"],
    ["R-444", "G09/09PhysX/09MG1/EEE", "G09/09FPWBE1/09BE1/HHH"],
    ["R-555", "G11/11HHistP/G11/III", "G11/11SLatinP/G11/JJJ", "G11/11HEngQ/G11/KKK"],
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
    assert report["unmapped"] == {"11SLatin": 1}  # no Latin in the curriculum
    assert report["support"] == {"09CoSkill": 1}
    assert "11HEng" in report["guessed"]
    assert report["sets_with_several_teachers"] == 1  # 11HHistP: III and LLL
    assert report["students"] == {7: 2, 8: 2, 9: 2, 11: 2}


def test_only_reads_files_in_data_private(tmp_path):
    with pytest.raises(NotPrivate):
        private_file(tmp_path / "class_lists.csv")


HEAD = ("", "BS", "BES", "TG", "L1", "BRE", "L2", "L3", "LU1", "LU2", "L4", "L5", "AFS", "AS")


def day(name: str, **cells: str) -> tuple:
    return (name, *(cells.get(c, "") for c in HEAD[1:]))


# A made-up TTS sheet: a teacher header, the column row, then D1-D10 rows of "set\nroom".
TIMETABLE = [
    ("Teacher Timetable: AAA ",),
    HEAD,
    day("D1", TG="08RegXY1\n1C1", L1="08MathsP\n3D1", L2="07MathsP\n3D1", BRE="Can1"),
    ("Teacher Timetable: EEE",),
    HEAD,
    day("D1", L1="09CoBioS\nL5"),
    day("D2", L3="11HHistP\n1C2\n11SHistQ\n1C2"),
    ("Teacher Timetable: III",),
    HEAD,
    day("D6", L1="11HHistP\n1C2"),
    ("Teacher Timetable: GGG",),
    HEAD,
    day("D3", L4="09PEMG1"),  # PE outdoors: the export gives no room
]


def realistic(tmp_path: Path):
    build(tmp_path)  # writes the class list
    rows, links, report = school_tables(tmp_path / "class_lists.csv", TIMETABLE, CONFIG)
    return {name: rows_ for name, (_, rows_) in rows.items()}, links, report


def test_timetable_cells_become_lessons_and_duties_are_skipped():
    tt = read_timetable(TIMETABLE)
    assert ("AAA", "A-MON-TG", "08RegXY1", "1C1") in tt.lessons
    assert ("AAA", "A-MON-P1", "08MathsP", "3D1") in tt.lessons
    assert ("III", "B-MON-P1", "11HHistP", "1C2") in tt.lessons
    assert tt.joint == {("11HHistP", "11SHistQ")}
    assert not +tt.skipped  # the canteen duty sits in a break column
    assert ("GGG", "A-WED-P4", "09PEMG1", NO_ROOM) in tt.lessons  # bug fix, 6 Dec 2026
    assert len(tt.lessons) == 8


def test_realistic_school_uses_real_lessons_rooms_and_teachers(tmp_path):
    t, links, report = realistic(tmp_path)
    assert ("08MathsP", "A-MON-P1", "AAA", "3D1") in t["lessons"]
    assert {s[0] for s in t["sets"] if s[2] == 7} == {"07MathsP"}  # the real G7 set only
    rooms = {r[0]: r for r in t["rooms"]}
    assert rooms["L5"][3] == "Science Lab"  # mostly science taught there
    assert rooms["3D1"][3] == "General"
    assert ("11HHistP", "11SHistQ", "Taught together in the timetable") in t["joint_sets"]
    teachers = {r[0]: r for r in t["teachers"]}
    assert teachers["AAA"][2] == "Mathematics"
    assert "BBB" in teachers  # 08L2ChiP: no lessons yet, still has its class-list teacher
    sets = {s[0]: s for s in t["sets"]}
    assert sets["11SHistQ"][1] == "IB-HIS-SL"  # in the timetable only
    assert sets["08MathsP"][5] == "3D1"  # default room
    assert links["teacher01"][0] in teachers


def test_realistic_school_keeps_students_synthetic(tmp_path):
    t, _, report = realistic(tmp_path)
    ids = {s[0] for s in t["students"]} | {e[0] for e in t["enrolments"]}
    assert not ids & {r[0] for r in ROWS}
    g7 = {s[0] for s in t["students"] if s[2] == 7}
    assert {e[1] for e in t["enrolments"] if e[0] in g7} == {"07MathsP"}
    assert report["g7_enrolments_without_a_real_set"] == 3  # 07L2ChiP, 07RegXY1, 07FLSpaQ


def test_courses_added_on_5_dec_map_real_codes():
    """Owner approved, 5 Dec 2026: these real sets were on the placeholder course."""
    from seed.import_real import course_for

    expected = {
        "11SEnLLP": "IB-ENGLL-SL",
        "12SJpnAbP": "IB-JPNAI-SL",
        "11SGermP": "IB-GERB-SL",
        "07L1GerU": "G78-GER-L1",
        "07L1IndU": "G78-INM-L1",
        "10L1IndR": "IG-INM-L1",
        "10L1VietR": "IG-VIE-L1",
        "10FCEAP": "FC-EAL",
    }
    assert {code: course_for(code, COURSES)[0] for code in expected} == expected
    assert COURSES["FC-EAL"].lessons == 8
    assert COURSES["IB-ENGLL-SL"].lessons == 5
