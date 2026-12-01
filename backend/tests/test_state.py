import pytest

from app.state import Change, UnknownRecord
from tests.factories import state, student


def test_apply_returns_a_new_state_and_leaves_the_original_alone():
    before = state([student()])
    after = before.apply(Change(add=(("S0001", "IG-ECO-1"),)))
    assert ("S0001", "IG-ECO-1") in after.enrolments
    assert before.enrolments == frozenset()
    assert after.sets_of_student("S0001") == ["IG-ECO-1"]
    assert before.sets_of_student("S0001") == []


def test_apply_removes_enrolments():
    s = state([student()]).apply(Change(add=(("S0001", "IG-ECO-1"), ("S0001", "IG-ART-1"))))
    after = s.apply(Change(remove=(("S0001", "IG-ECO-1"),)))
    assert after.sets_of_student("S0001") == ["IG-ART-1"]


def test_apply_rejects_unknown_records():
    with pytest.raises(UnknownRecord):
        state([student()]).apply(Change(add=(("S0001", "NOPE-1"),)))
    with pytest.raises(UnknownRecord):
        state([student()]).apply(Change(add=(("S9999", "IG-ECO-1"),)))


def test_sets_of_course():
    s = state()
    assert [x.code for x in s.sets_of_course("IG-ECO")] == ["IG-ECO-1"]
    assert s.sets_of_course("IG-GEO") == []
