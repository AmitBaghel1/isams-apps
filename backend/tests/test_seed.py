"""The seeded demo school (seed/generate.py): repeatable, clash-free, valid for every student."""

from collections import Counter, defaultdict

import pytest
from psycopg import sql

from app.db import connect
from seed.generate import build_school, tables
from seed.timetabler import PERIODS


@pytest.fixture(scope="module")
def school():
    return build_school()


@pytest.fixture(scope="module")
def rows(school):
    return tables(school)


def test_two_runs_produce_identical_output(rows):
    assert tables(build_school()) == rows


def test_school_size(school):
    assert len(school.students) == 600
    assert Counter(s.grade for s in school.students) == {g: 100 for g in range(7, 13)}
    assert sum(s.programme == "FC" for s in school.students) == 40
    assert len(school.rooms) == 50
    assert len(PERIODS) == 50
    assert sum(t.is_external_tutor for t in school.teachers) == 6
    assert sum(bool(t.unavailable) for t in school.teachers) == 6  # part-timers


def test_no_teacher_or_room_is_double_booked(rows):
    lessons = rows["lessons"][1]
    teacher_slots = Counter((teacher, period) for _, period, teacher, _ in lessons)
    room_slots = Counter((room, period) for _, period, _, room in lessons)
    assert max(teacher_slots.values()) == 1
    assert max(room_slots.values()) == 1


def test_every_student_has_50_clash_free_lessons(school):
    periods_of = {s.code: s.periods for s in school.sets}
    timetable = defaultdict(list)
    for sset in school.sets:
        for sid in sset.students:
            timetable[sid] += periods_of[sset.code]
    assert len(timetable) == 600
    for sid, periods in timetable.items():
        assert len(periods) == 50, sid  # SEL_TOTAL_50
        assert set(periods) == set(PERIODS), sid  # no clash, no gap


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
        assert t and s.course.code in t.can_teach, s.code  # TEACHER_QUALIFIED
        assert not set(s.periods) & t.unavailable, s.code
    for t in school.teachers:
        assert len(t.busy) <= t.max_per_cycle, t.code
    for s in school.sets:
        if s.home_language:
            assert s.teacher and s.teacher.is_external_tutor
            assert s.home_language in s.teacher.languages


def test_rooms_fit_the_set_and_specialist_courses_get_specialist_rooms(school):
    specialist = school.config.rules.thresholds.specialist_rooms
    for s in school.sets:
        for room in s.rooms.values():
            assert room.capacity >= len(s.students), s.code  # ROOM_CAPACITY
            if s.course.category in specialist:
                assert room.type in specialist[s.course.category], s.code  # ROOM_TYPE
        assert len(s.students) <= s.capacity, s.code  # SEAT_AVAILABLE holds at the start


def test_ib_sets_leave_seats_for_placement(school):
    ib = [s for s in school.sets if s.course.level in ("HL", "SL", "ab_initio")]
    filled = sum(len(s.students) for s in ib) / sum(s.capacity for s in ib)
    assert 0.75 <= filled <= 0.95


def test_language_rules_hold_for_every_student(school):
    langs = school.config.languages
    courses_of = defaultdict(list)
    for s in school.sets:
        for sid in s.students:
            courses_of[sid].append(s)
    for student in school.students:
        taken = courses_of[student.id]
        if any(s.home_language for s in taken):  # LANG_HOME_ELIGIBLE
            assert (student.mtl_status == "MTL-in-lieu"
                    or student.home_language not in langs.school_languages), student.id  # fmt: skip
        if student.residency in ("SC", "PR"):  # LANG_MTL_SCPR
            spoken = {s.course.language for s in taken if s.course.language}
            allowed = set(langs.mtl) | (
                set(langs.mtl_in_lieu) if student.mtl_status == "MTL-in-lieu" else set()
            )
            assert spoken & allowed, student.id
        if student.programme != "IBDP":  # SEL_ONE_LANGUAGE
            assert sum(1 for s in taken if s.course.language_type) == 1, student.id


def test_ib_combinations_follow_the_group_rules(school):
    by_student = defaultdict(list)
    for s in school.sets:
        if s.course.level in ("HL", "SL", "ab_initio"):
            for sid in s.students:
                by_student[sid].append(s.course)
    assert len(by_student) == 200
    for sid, subjects in by_student.items():
        assert len(subjects) == 6, sid  # IB_SIX_SUBJECTS
        assert sum(c.level == "HL" for c in subjects) == 3, sid  # IB_HL_SL_SPLIT
        groups = [set(c.ib_groups) for c in subjects]
        for g in (1, 2, 3, 4, 5):  # IB_GROUPS_1_TO_5
            assert any(g in gs for gs in groups), (sid, g)
        names = [c.name for c in subjects]
        assert len(names) == len(set(names)), sid


def test_demo_teachers_teach_the_scenario_sets(school):
    teacher_of = {s.code: s.teacher.code for s in school.sets if s.teacher}
    links = school.demo_links
    assert links["teacher01"] == teacher_of["9CHE-1"]
    assert links["teacher02"] == teacher_of["11ECOHL-1"]
    part_timer = next(t for t in school.teachers if t.code == links["teacher05"])
    assert part_timer.department == "Physical Education" and part_timer.unavailable


# ---------------------------------------------------------------- the loaded database


def test_loaded_database_matches_the_generator(rows, db_status):
    with connect() as conn:
        for table in ("students", "teachers", "rooms", "sets", "lessons", "enrolments"):
            row = conn.execute(
                sql.SQL("select count(*) from {}").format(sql.Identifier(table))
            ).fetchone()
            assert row and row[0] == len(rows[table][1]), f"{table}: run `python -m seed.generate`"
        unlinked = conn.execute(
            "select username from demo_users where role = 'teacher' and teacher_code is null"
        ).fetchall()
        assert unlinked == []
