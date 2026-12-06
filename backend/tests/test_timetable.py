"""Day 10: timetable change rules, scenarios 1-3 and POST /requests/validate (seeded DB)."""

import pytest
from fastapi.testclient import TestClient

from app.auth import DemoUser
from app.config import load_config
from app.main import app
from app.settings import settings
from app.state import get_state
from app.timetable import BadChange, ChangeRequest, resolve, validate

client = TestClient(app)
CFG = load_config(settings.config_dir)
TIMETABLER = DemoUser("timetabler", "Timetabler", "timetabler", None, ())


@pytest.fixture
def state(db_status):
    return get_state()


def check(state, *changes):
    return validate(state, CFG, TIMETABLER, ChangeRequest.model_validate({"changes": changes}))


def rules(state, *changes) -> set[str]:
    return {v.rule for v in check(state, *changes).violations}


def room(code, period, to):
    return {"type": "room_change", "set": code, "period": period, "room": to}


def move(code, period, to):
    return {"type": "lesson_move", "set": code, "period": period, "to_period": to}


def swap(a, pa, b, pb):
    return {"type": "lesson_swap", "a": {"set": a, "period": pa}, "b": {"set": b, "period": pb}}


def free_rooms(state, period, kind):
    booked = {x.room for x in state.lessons_at(period)}
    return sorted(r.code for r in state.rooms.values() if r.type == kind and r.code not in booked)


# Scenario 3 (BEHAVIOUR.md section 7): T101 teaches 7GEO-2 and 7HIS-2 to the same band.
SCENARIO_3 = swap("7GEO-2", "A-TUE-P3", "7HIS-2", "A-TUE-P5")


# ---------------------------------------------------------------- scenarios


def test_scenario_1_booked_lab_fails_room_free_with_3_free_labs(state):
    lab = next(
        x.room
        for x in state.lessons_at("B-MON-P2")
        if state.rooms[x.room].type == "Science Lab" and x.set_code != "9CHE-1"
    )
    report = check(state, room("9CHE-1", "B-MON-P2", lab))
    assert report.status == "fail" and [v.rule for v in report.violations] == ["ROOM_FREE"]
    labs = [s.entities[0] for s in report.suggestions]
    assert len(labs) == 3 and all(state.rooms[r].type == "Science Lab" for r in labs)
    for r in labs:  # each suggestion has already been checked
        assert check(state, room("9CHE-1", "B-MON-P2", r)).status == "pass"


def test_scenario_2_names_the_4_students_with_physics(state):
    report = check(state, move("11ECOHL-1", "A-TUE-P5", "A-WED-P4"))
    (v,) = report.violations
    assert v.rule == "STUDENTS_FREE" and v.severity == "hard"
    students = [e for e in v.entities if e.startswith("S")]
    assert len(students) == 4 and "11PHYHL-2" in v.entities and "A-WED-P4" in v.entities
    assert set(students) <= set(state.students_of_set("11PHYHL-2"))
    assert report.suggestions and all(
        s.kind == "free_period" for s in report.suggestions
    )  # free periods where the teacher and the whole set are free


def test_scenario_3_teacher_swap_passes(state):
    assert check(state, SCENARIO_3).status == "pass"


# ---------------------------------------------------------------- each rule: fail, then pass


def test_room_free(state):
    assert "ROOM_FREE" in rules(state, move("7GEO-2", "A-TUE-P3", "A-TUE-P5"))
    assert "ROOM_FREE" not in rules(state, SCENARIO_3)


def test_room_capacity(state):
    study = next(iter(state.periods_of_set("11STU-1")))
    small = free_rooms(state, study, "General")[0]
    assert "ROOM_CAPACITY" in rules(state, room("11STU-1", study, small))
    lab = free_rooms(state, "B-MON-P2", "Science Lab")[0]
    assert "ROOM_CAPACITY" not in rules(state, room("9CHE-1", "B-MON-P2", lab))


def test_room_type_is_hard_for_specialist_courses_and_soft_otherwise(state):
    period, general = next(
        (p, rooms[0])
        for p in sorted(state.periods_of_set("9CHE-1"))
        if (rooms := free_rooms(state, p, "General"))
    )
    (v,) = check(state, room("9CHE-1", period, general)).violations
    assert (v.rule, v.severity) == ("ROOM_TYPE", "hard")
    maths = next(
        (x, labs[0])
        for x in state.lessons
        if x.set_code == "9MAT-1" and (labs := free_rooms(state, x.period, "Science Lab"))
    )
    lesson, lab = maths
    report = check(state, room("9MAT-1", lesson.period, lab))
    assert [(v.rule, v.severity) for v in report.violations] == [("ROOM_TYPE", "soft")]
    assert report.status == "warn"
    lab = free_rooms(state, "B-MON-P2", "Science Lab")[0]
    assert "ROOM_TYPE" not in rules(state, room("9CHE-1", "B-MON-P2", lab))


def test_teacher_free(state):
    assert "TEACHER_FREE" in rules(state, move("11ECOHL-1", "A-TUE-P5", "A-TUE-P4"))
    assert "TEACHER_FREE" not in rules(state, SCENARIO_3)


def test_teacher_free_includes_a_part_timers_day_off(state):
    t, lesson = next(
        (t, x)
        for t in state.teachers.values()
        if t.unavailable
        for x in state.lessons
        if x.teacher == t.code and x.period in state.lesson_periods
    )
    off = sorted(t.unavailable)[0]
    report = check(state, move(lesson.set_code, lesson.period, off))
    assert any(
        v.rule == "TEACHER_FREE" and "isn't available" in v.message for v in report.violations
    )


def test_teacher_qualified(state):
    lesson = state.lesson("9CHE-1", "B-MON-P2")
    unqualified = next(
        t for t in sorted(state.teachers) if "IG-CHE" not in state.teachers[t].can_teach
    )
    assert "TEACHER_QUALIFIED" in rules(state, {**_reassign(lesson), "teacher": unqualified})
    qualified = next(
        t
        for t in sorted(state.teachers)
        if "IG-CHE" in state.teachers[t].can_teach and t != lesson.teacher
    )
    assert "TEACHER_QUALIFIED" not in rules(state, {**_reassign(lesson), "teacher": qualified})


def _reassign(lesson):
    return {"type": "reassign", "set": lesson.set_code, "period": lesson.period}


def test_teacher_load(state):
    """The busiest teacher is given enough extra lessons to pass their cycle limit. (A day
    has 5 periods and the daily limit is 5, so the daily limit can't be passed here.)"""
    teaching = set(state.lesson_periods)

    def periods_of(code):
        return {x.period for x in state.lessons if x.teacher == code and x.period in teaching}

    code = max(sorted(state.teachers), key=lambda c: len(periods_of(c)))
    t, mine = state.teachers[code], periods_of(code)
    need = (t.max_per_cycle or CFG.rules.thresholds.teacher_max_per_cycle) - len(mine) + 1
    extra, used = [], set(mine) | t.unavailable
    for x in state.lessons:
        if x.period in teaching and x.period not in used:
            extra.append({**_reassign(x), "teacher": code})
            used.add(x.period)
    assert "TEACHER_LOAD" in rules(state, *extra[:need])
    assert "TEACHER_LOAD" not in rules(state, SCENARIO_3)


def test_students_free(state):
    assert "STUDENTS_FREE" in rules(state, move("11ECOHL-1", "A-TUE-P5", "A-WED-P4"))
    assert "STUDENTS_FREE" not in rules(state, SCENARIO_3)


def test_lesson_count_kept(state):
    p1, p2 = sorted(state.periods_of_set("9CHE-1"))[:2]
    assert "LESSON_COUNT_KEPT" in rules(state, move("9CHE-1", p1, p2))
    assert "LESSON_COUNT_KEPT" not in rules(state, SCENARIO_3)


def test_same_day_limit(state):
    """Two more lessons onto a day the set already meets: three that day."""
    periods = sorted(state.periods_of_set("9CHE-1"))
    day = periods[0].rsplit("-", 1)[0]
    free = [p for p in state.lesson_periods if p.startswith(day) and p not in periods][:2]
    changes = [move("9CHE-1", periods[i + 1], to) for i, to in enumerate(free)]
    found = check(state, *changes).violations
    assert any(v.rule == "SAME_DAY_LIMIT" and v.severity == "soft" for v in found)
    assert "SAME_DAY_LIMIT" not in rules(state, SCENARIO_3)


def test_swap_atomic(state):
    p = sorted(state.periods_of_set("9CHE-1"))[0]
    other = next(x.set_code for x in state.lessons_at(p) if x.set_code != "9CHE-1")
    assert "SWAP_ATOMIC" in rules(state, swap("9CHE-1", p, other, p))  # same period
    with pytest.raises(BadChange):  # a lesson with itself changes nothing (day 12 fix)
        check(state, swap("9CHE-1", p, "9CHE-1", p))
    # Each half alone clashes with the other half; the swap as one change passes.
    assert "TEACHER_FREE" in rules(state, move("7GEO-2", "A-TUE-P3", "A-TUE-P5"))
    assert "SWAP_ATOMIC" not in rules(state, SCENARIO_3)


# ---------------------------------------------------------------- shape, joint sets, scope


def test_a_joint_pair_moves_together(state):
    hl, sl = "11BIOHL-1", "11BIOSL-1"
    shared = sorted(state.periods_of_set(hl) & state.periods_of_set(sl))[0]
    request = ChangeRequest.model_validate({"changes": [move(hl, shared, "A-MON-P1")]})
    trial = resolve(state, CFG, TIMETABLER, request)
    assert {new.set_code for _, new in trial.moved} == {hl, sl}


def test_study_periods_are_free_time(state):
    """Only the 4 Physics students clash in a study period; the rest of the class is free."""
    (v,) = check(state, move("11ECOHL-1", "A-TUE-P5", "A-WED-P4")).violations
    assert "11STU-1" not in v.entities and "11STU-2" not in v.entities


def as_user(username):
    return {"X-Demo-User": username}


def test_teachers_change_only_their_own_lessons(db_status):
    body = {"changes": [room("9CHE-1", "B-MON-P2", "L18")]}
    assert (
        client.post("/requests/validate", json=body, headers=as_user("teacher01")).status_code
        == 200
    )
    assert (
        client.post("/requests/validate", json=body, headers=as_user("teacher02")).status_code
        == 403
    )
    assert (
        client.post("/requests/validate", json=body, headers=as_user("igcsecoord")).status_code
        == 403
    )
    assert (
        client.post("/requests/validate", json=body, headers=as_user("timetabler")).status_code
        == 200
    )


def test_bad_changes_are_rejected(db_status):
    def post(change):
        body = {"changes": [change]}
        return client.post("/requests/validate", json=body, headers=as_user("timetabler"))

    assert post(move("9CHE-1", "B-MON-P2", "A-MON-TG")).status_code == 400  # registration
    assert post(move("9CHE-1", "A-MON-P9", "A-MON-P1")).status_code == 404  # no such lesson
    assert post(room("9CHE-1", "B-MON-P2", "NOPE")).status_code == 404
    assert post({"type": "teleport"}).status_code == 422


def test_a_change_that_leaves_the_timetable_as_it_is_is_rejected(state):
    """A swap trades period and room, so swapping two lessons of one set changes nothing.
    Found on day 12: the day 11 demo of scenario 3 'passed' with such a swap."""

    def post(change):
        body = {"changes": [change]}
        return client.post("/requests/validate", json=body, headers=as_user("timetabler"))

    a, b = sorted(state.periods_of_set("9CHE-1"))[:2]
    assert post(swap("9CHE-1", a, "9CHE-1", b)).status_code == 400
    lesson = state.lesson("9CHE-1", a)
    assert post(room("9CHE-1", a, lesson.room)).status_code == 400
    assert post(move("9CHE-1", a, a)).status_code == 400


def test_scenario_3_is_a_teachers_own_swap(db_status):
    """Acceptance (day 11): a teacher user runs scenario 3. teacher03 teaches both lessons."""
    body = {"changes": [SCENARIO_3]}
    found = client.post("/requests/validate", json=body, headers=as_user("teacher03"))
    assert found.status_code == 200 and found.json()["status"] == "pass"


def test_the_room_picker_leaves_out_the_no_room_placeholder():
    """Rehearsal, 6 Dec 2026: lessons with no room (e.g. PE) sit in NOROOM, which isn't a room."""
    from dataclasses import replace

    from app.state import Room, State
    from app.timetable import NO_ROOM, options

    rooms = {"L1": Room("L1", "L", 28, "Science Lab"), NO_ROOM: Room(NO_ROOM, "", 28, "General")}
    state = State(1, {}, {}, {}, frozenset(), ())
    codes = [r["code"] for r in options(replace(state, rooms=rooms))["rooms"]]
    assert codes == ["L1"]


def test_two_roomless_lessons_at_one_period_are_not_a_room_clash(state):
    """Rehearsal, 6 Dec 2026: moving a roomless PE lesson onto another roomless lesson's
    period reported 'NOROOM is booked'. NOROOM isn't a room, so it can't be double-booked."""
    from dataclasses import replace

    from app.state import Room
    from app.timetable import NO_ROOM

    mine = state.lesson("7GEO-2", "A-TUE-P3")
    theirs = next(x for x in state.lessons_at("A-TUE-P5") if x.room == mine.room)
    roomless = {mine: replace(mine, room=NO_ROOM), theirs: replace(theirs, room=NO_ROOM)}
    state = replace(
        state,
        lessons=tuple(roomless.get(x, x) for x in state.lessons),
        rooms={**state.rooms, NO_ROOM: Room(NO_ROOM, "", 28, "General")},
    )
    assert "ROOM_FREE" not in rules(state, move("7GEO-2", "A-TUE-P3", "A-TUE-P5"))
