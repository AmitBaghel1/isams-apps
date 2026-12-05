"""Day 12b: stress tests. Hypothesis generates thousands of random changes against the seeded
school and checks the rules that must always hold, whatever the change.

Runs are repeatable (`derandomize=True`): the same examples every time, in CI and locally.
"""

from collections import Counter

import pytest
from hypothesis import HealthCheck, event, given, settings
from hypothesis import strategies as st

from app import approval
from app.auth import DemoUser
from app.config import load_config
from app.db import connect
from app.settings import settings as app_settings
from app.state import FREE_TIME, Change, State, UnknownRecord, get_state
from app.timetable import BadChange, ChangeRequest, resolve, save, validate
from app.timetable import _free_rooms as free_rooms
from tests.conftest import restored

CFG = load_config(app_settings.config_dir)
TIMETABLER = DemoUser("timetabler", "Timetabler", "timetabler", None, ())
STRESS = settings(
    max_examples=300,
    deadline=None,
    derandomize=True,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture],
)


@pytest.fixture(scope="module")
def school(db_status) -> State:
    return get_state()


def teaching(state: State) -> list:
    return sorted(
        (x for x in state.lessons if x.period in state.lesson_periods),
        key=lambda x: (x.set_code, x.period),
    )


@st.composite
def changes(draw, state: State):
    """A random change. Rooms, periods and swap partners are biased towards plausible
    choices (free rooms, the same teacher's lessons) so that plenty of them pass."""
    lessons = teaching(state)
    x = draw(st.sampled_from(lessons))
    ref = {"set": x.set_code, "period": x.period}
    kind = draw(st.sampled_from(["room_change", "lesson_move", "lesson_swap", "reassign"]))
    if kind == "room_change":
        free = [r.code for r in free_rooms(state, CFG, x.set_code, x.period)]
        room = draw(st.sampled_from(free or sorted(state.rooms)))
        return {"type": kind, **ref, "room": room}
    if kind == "lesson_move":
        to = draw(st.sampled_from(state.lesson_periods))
        free = [r.code for r in free_rooms(state, CFG, x.set_code, to)]
        room = draw(st.one_of(st.none(), st.sampled_from(free or sorted(state.rooms))))
        return {"type": kind, **ref, "to_period": to} | ({"room": room} if room else {})
    if kind == "lesson_swap":
        mine = [y for y in lessons if y.teacher == x.teacher and y.set_code != x.set_code]
        y = draw(st.sampled_from(mine or lessons))
        return {"type": kind, "a": ref, "b": {"set": y.set_code, "period": y.period}}
    return {"type": kind, **ref, "teacher": draw(st.sampled_from(sorted(state.teachers)))}


def check(state: State, change: dict):
    """(report, state after), or None when the change is refused outright (400/404)."""
    request = ChangeRequest.model_validate({"changes": [change]})
    try:
        report = validate(state, CFG, TIMETABLER, request)
        trial = resolve(state, CFG, TIMETABLER, request)
    except (BadChange, UnknownRecord):
        return None
    return report, trial


def clashes(state: State, periods: set[str]) -> set[tuple]:
    """Double bookings at some periods: a room or teacher with two classes (a joint HL/SL
    pair is one class), or a student with two lessons (study is free time)."""
    found = set()
    for p in periods:
        here = state.lessons_at(p)
        unit = {
            x.set_code: min(x.set_code, state.partner.get(x.set_code, x.set_code)) for x in here
        }
        for attr in ("room", "teacher"):
            users: dict[str, set[str]] = {}
            for x in here:
                users.setdefault(getattr(x, attr), set()).add(unit[x.set_code])
            found |= {(attr, p, who) for who, units in users.items() if len(units) > 1}
        busy = Counter(
            sid
            for x in here
            if state.sets[x.set_code].course not in FREE_TIME
            for sid in state.students_of_set(x.set_code)
        )
        found |= {("student", p, sid) for sid, n in busy.items() if n > 1}
    return found


def lesson_counts(state: State) -> Counter:
    return Counter(x.set_code for x in state.lessons)


@STRESS
@given(data=st.data())
def test_a_passing_change_never_double_books_or_loses_a_lesson(school, data):
    change = data.draw(changes(school))
    found = check(school, change)
    if found is None:
        event("refused")
        return
    report, trial = found
    event(report.status)
    if report.status == "fail":
        return
    touched = {p for old, new in trial.moved for p in (old.period, new.period)}
    assert clashes(trial.after, touched) <= clashes(school, touched), change
    assert lesson_counts(trial.after) == lesson_counts(school), change


@STRESS
@given(data=st.data())
def test_passing_changes_applied_one_after_another_stay_clash_free(school, data):
    """Approving requests in turn re-checks each against the state the last one left.
    However many pass, the timetable never gains a double booking."""
    state, touched = school, set()
    for _ in range(data.draw(st.integers(2, 5))):
        found = check(state, data.draw(changes(state)))
        if found is None or found[0].status == "fail":
            continue
        state = state.apply(Change(lessons=found[1].moved))
        touched |= {p for old, new in found[1].moved for p in (old.period, new.period)}
    assert clashes(state, touched) <= clashes(school, touched)
    assert lesson_counts(state) == lesson_counts(school)


@STRESS
@given(data=st.data())
def test_a_change_that_changes_nothing_is_always_refused(school, data):
    x = data.draw(st.sampled_from(teaching(school)))
    ref = {"set": x.set_code, "period": x.period}
    for change in (
        {"type": "room_change", **ref, "room": x.room},
        {"type": "lesson_move", **ref, "to_period": x.period},
        {"type": "reassign", **ref, "teacher": x.teacher},
    ):
        assert check(school, change) is None, change


# ---------------------------------------------------------------- through the database


def _db_lessons() -> set[tuple]:
    with connect() as conn:
        return set(conn.execute("select set_code, period_id, teacher_code, room_code from lessons"))


def _version() -> int:
    with connect() as conn:
        row = conn.execute("select version from snapshot").fetchone()
    assert row
    return row[0]


def _save(change: dict) -> str:
    request = ChangeRequest.model_validate({"changes": [change]})
    return save(get_state(), CFG, TIMETABLER, request)["id"]


@settings(
    max_examples=12,
    deadline=None,
    derandomize=True,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture],
)
@given(data=st.data())
def test_an_approval_applies_exactly_what_was_checked_or_nothing(school, data):
    """Approved: the database holds exactly the checked result. Refused: nothing changes."""
    change = data.draw(changes(school))
    found = check(school, change)
    if found is None:
        return
    report, trial = found
    with restored():
        before, version = _db_lessons(), _version()
        rid = _save(change)
        try:
            approval.approve(CFG, TIMETABLER, rid, {v.rule: "stress" for v in report.violations})
        except approval.NotApprovable:
            assert report.status == "fail"
            assert _db_lessons() == before and _version() == version
            return
        assert report.status != "fail"
        expected = before - {tuple(vars(o).values()) for o, _ in trial.moved}
        expected |= {tuple(vars(n).values()) for _, n in trial.moved}
        assert _db_lessons() == expected and _version() == version + 1
