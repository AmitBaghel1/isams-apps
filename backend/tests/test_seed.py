"""The synthetic school (seed/generate.py): repeatable, clash-free, and built like the real one."""

from collections import Counter, defaultdict

import pytest
from psycopg import sql

from app.db import connect
from seed.generate import (
    BAND_LETTERS,
    COHORTS,
    SCENARIO_2_ECONOMICS,
    SCENARIO_2_PHYSICS,
    build_school,
    tables,
)
from seed.timetabler import PERIODS, REG_PERIODS


@pytest.fixture(scope="module")
def school():
    return build_school()


@pytest.fixture(scope="module")
def rows(school):
    return tables(school)


@pytest.fixture(scope="module")
def sets_of(school):
    by_student = defaultdict(list)
    for s in school.sets:
        for sid in s.students:
            by_student[sid].append(s)
    return by_student


def test_two_runs_produce_identical_output(rows):
    assert tables(build_school()) == rows


def test_school_is_at_the_real_size(school):
    assert len(school.students) == sum(size for _, _, _, size, _, _ in COHORTS)
    per_grade = Counter(s.grade for s in school.students)
    assert all(200 <= n <= 250 for g, n in per_grade.items() if g != 10)
    assert per_grade[7] < per_grade[8]  # G7: same structure as G8, fewer forms
    forms = defaultdict(set)
    for s in school.students:
        forms[s.grade].add(s.tutor_group)
    expected = defaultdict(int)
    for _, grade, _, _, _, n_forms in COHORTS:
        expected[grade] += n_forms
    assert {g: len(f) for g, f in forms.items()} == expected  # FC forms don't reuse IGCSE labels
    assert len(school.rooms) == 120
    assert sum(bool(t.unavailable) for t in school.teachers) == 6  # part-timers


def test_no_teacher_or_room_is_double_booked_except_joint_sets(school, rows):
    joint = {frozenset((a.code, b.code)) for a, b in school.joint}
    for key in ("teacher_code", "room_code"):
        col = rows["lessons"][0].index(key)
        booked = defaultdict(set)
        for row in rows["lessons"][1]:
            booked[(row[col], row[1])].add(row[0])
        for slot, codes in booked.items():
            assert len(codes) == 1 or frozenset(codes) in joint, (key, slot, codes)


def test_every_student_has_50_clash_free_lessons_and_registration(school, sets_of):
    study = {p for s in school.sets if s.course.code == "IB-STU" for p in s.periods}
    for student in school.students:
        taken = sets_of[student.id]
        periods = [p for s in taken for p in s.periods]
        lessons = [p for p in periods if p in PERIODS]
        assert len(lessons) == 50, student.id  # SEL_TOTAL_50
        if any(s.code == SCENARIO_2_PHYSICS for s in taken):
            # Scenario 2: one Physics lesson is in study time, leaving its old period free.
            (twice,) = [p for p, n in Counter(lessons).items() if n == 2]
            assert twice in study and len(set(lessons)) == 49, student.id
        else:
            assert set(lessons) == set(PERIODS), student.id
        assert sorted(p for p in periods if p in REG_PERIODS) == sorted(REG_PERIODS), student.id


def test_scenario_2_four_of_the_economics_class_have_physics_in_study_time(school):
    by_code = {s.code: s for s in school.sets}
    eco, phy = by_code[SCENARIO_2_ECONOMICS], by_code[SCENARIO_2_PHYSICS]
    assert len(set(eco.students) & set(phy.students)) == 4
    assert set(phy.periods) & set(by_code["11STU-1"].periods)


def test_every_set_has_lessons_a_teacher_and_rooms(school):
    for s in school.sets:
        assert s.periods and s.teacher and len(s.rooms) == len(s.periods), s.code
        assert len(s.periods) == s.course.lessons, s.code  # LESSON_COUNT_KEPT


def test_no_set_meets_more_than_twice_a_day(school):
    for s in school.sets:
        days = Counter(p.rsplit("-", 1)[0] for p in s.periods)
        assert max(days.values()) <= 2, s.code  # SAME_DAY_LIMIT


def test_teachers_are_qualified_available_and_within_load(school):
    for s in school.sets:
        t = s.teacher
        assert t, s.code
        if s.course.code != "REG":
            assert s.course.code in t.can_teach, s.code  # TEACHER_QUALIFIED
            assert not set(s.periods) & t.unavailable, s.code
    for t in school.teachers:
        assert len(t.busy & set(PERIODS)) <= t.max_per_cycle, t.code
    tutors = [s.teacher.code for s in school.sets if s.course.code == "REG" and s.teacher]
    assert len(tutors) == len(set(tutors)), "one form per tutor"


def test_rooms_fit_the_set_and_specialist_courses_get_specialist_rooms(school):
    specialist = school.config.rules.thresholds.specialist_rooms
    for s in school.sets:
        if s.shares_with is not None:
            continue  # its host's rooms were sized for both
        for room in s.rooms.values():
            assert room.capacity >= s.size, s.code  # ROOM_CAPACITY (joint sets combined)
            if s.course.category in specialist:
                assert room.type in specialist[s.course.category], s.code  # ROOM_TYPE
        assert len(s.students) <= s.capacity, s.code


def test_ib_hl_and_sl_share_lessons_with_one_teacher_and_room(school):
    assert school.joint, "some IB subjects are taught HL and SL together"
    for hl, sl in school.joint:
        assert hl.course.level == "HL" and sl.course.level in ("SL", "ab_initio")
        assert set(sl.periods) < set(hl.periods)
        assert len(hl.periods) - len(sl.periods) == 3  # the HL extension
        assert sl.teacher is hl.teacher
        assert all(sl.rooms[p] is hl.rooms[p] for p in sl.periods)


def test_ib_combinations_follow_the_group_rules(school, sets_of):
    ib = [s for s in school.students if s.programme == "IBDP"]
    assert ib
    for student in ib:
        subjects = [s.course for s in sets_of[student.id]
                    if s.course.level in ("HL", "SL", "ab_initio")]  # fmt: skip
        assert len(subjects) == 6, student.id  # IB_SIX_SUBJECTS
        assert sum(c.level == "HL" for c in subjects) == 3, student.id  # IB_HL_SL_SPLIT
        for g in (1, 2, 3, 4, 5):  # IB_GROUPS_1_TO_5
            assert any(g in c.ib_groups for c in subjects), (student.id, g)
        assert len({c.name for c in subjects}) == 6, student.id
        languages = [c.language for c in subjects if c.language]
        assert len(languages) == len(set(languages)), student.id  # IB_SAME_LANG_TWICE


def test_maths_hl_is_offered(school):
    assert any(s.course.code == "IB-MAA-HL" for s in school.sets)


def test_g7_8_are_banded_with_mixed_forms(school, sets_of):
    banded = school.config.curriculum.programmes["G78"].structure
    assert banded
    g78 = [s for s in school.students if s.programme == "G78"]
    for student in g78:
        assert student.band in BAND_LETTERS
        bands = {s.class_no for s in sets_of[student.id] if s.class_no and s.class_no > 0}
        assert len(bands) == 1, student.id  # BAND_INTACT
    for grade in (7, 8):
        forms = defaultdict(set)
        for s in g78:
            if s.grade == grade:
                forms[s.tutor_group].add(s.band)
        assert all(len(b) >= 4 for b in forms.values()), "forms mix the bands of their block"


def test_eal_replaces_the_right_subjects(school, sets_of):
    eal = [s for s in school.students if s.eal]
    programmes = {s.programme for s in eal}
    assert "G78" in programmes and programmes & {"IGCSE_A", "IGCSE_B"}
    for student in eal:
        codes = {s.course.code for s in sets_of[student.id]}
        if student.programme == "G78":  # EAL_REPLACES: English and History
            assert "G78-EAL" in codes and not codes & {"G78-ENG", "G78-HIS"}, student.id
        else:  # EAL_REPLACES: English only
            assert "IG-EAL" in codes and "IG-ENG" not in codes, student.id


def test_language_rules_hold_for_every_student(school, sets_of):
    langs = school.config.languages
    for student in school.students:
        taken = sets_of[student.id]
        if any(s.course.home_language for s in taken):  # LANG_HOME_ELIGIBLE
            assert (student.mtl_status == "MTL-in-lieu"
                    or student.home_language not in langs.school_languages), student.id  # fmt: skip
        if student.residency in ("SC", "PR"):  # LANG_MTL_SCPR (any tier counts)
            spoken = {s.course.language for s in taken if s.course.language}
            spoken |= {"Malay"} if "Indonesian/Malay" in spoken else set()
            allowed = set(langs.mtl) | (
                set(langs.mtl_in_lieu) if student.mtl_status == "MTL-in-lieu" else set()
            )
            assert spoken & allowed, student.id
        if student.programme != "IBDP":  # SEL_ONE_LANGUAGE
            assert sum(1 for s in taken if s.course.language) == 1, student.id


def test_demo_teachers_teach_the_scenario_sets(school):
    teacher_of = {s.code: s.teacher.code for s in school.sets if s.teacher}
    links = school.demo_links
    assert links["teacher01"] == teacher_of["9CHE-1"]
    assert links["teacher02"] == teacher_of["11ECOHL-1"]
    part_timer = next(t for t in school.teachers if t.code == links["teacher05"])
    assert part_timer.department == "Physical Education" and part_timer.unavailable


def test_scenario_8_set_is_full_and_a_parallel_set_has_seats(school):
    full = next(s for s in school.sets if s.code == "9L2CHI-1")
    assert full.size == full.capacity
    parallels = [s for s in school.sets if s.course is full.course and s is not full]
    assert any(s.size < s.capacity and s.column == full.column for s in parallels)


# ---------------------------------------------------------------- the loaded database


def test_loaded_database_matches_the_generator(rows, db_status):
    with connect() as conn:
        for table in ("students", "teachers", "rooms", "sets", "lessons", "enrolments",
                      "joint_sets", "periods"):  # fmt: skip
            row = conn.execute(
                sql.SQL("select count(*) from {}").format(sql.Identifier(table))
            ).fetchone()
            assert row and row[0] == len(rows[table][1]), f"{table}: run `python -m seed.generate`"
        unlinked = conn.execute(
            "select username from demo_users where role = 'teacher' and teacher_code is null"
        ).fetchall()
        assert unlinked == []
