from typing import Annotated

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient

from app.auth import DemoUser, OutOfScope, current_user
from app.main import app


def user(role: str, teacher_code: str | None = None, grades: tuple[int, ...] = ()) -> DemoUser:
    return DemoUser(
        username=role, display_name=role, role=role, teacher_code=teacher_code, grades=grades
    )


TIMETABLER = user("timetabler")
IGCSE = user("igcse_coordinator", grades=(9, 10))
IB = user("ib_coordinator", grades=(11, 12))
TEACHER = user("teacher", teacher_code="T001")


# ---------------------------------------------------------------- scope rules (no database)


@pytest.mark.parametrize("grade", [7, 8, 9, 10, 11, 12])
def test_timetabler_sees_every_grade(grade):
    TIMETABLER.require_grade(grade)


@pytest.mark.parametrize(
    ("coordinator", "allowed", "blocked"),
    [(IGCSE, [9, 10], [7, 8, 11, 12]), (IB, [11, 12], [7, 8, 9, 10])],
)
def test_coordinators_see_only_their_grades(coordinator, allowed, blocked):
    for grade in allowed:
        coordinator.require_grade(grade)
    for grade in blocked:
        with pytest.raises(OutOfScope):
            coordinator.require_grade(grade)


def test_teachers_see_no_grade_level_student_data():
    with pytest.raises(OutOfScope):
        TEACHER.require_grade(9)


def test_teacher_may_act_only_for_their_own_lessons():
    TEACHER.require_teacher("T001")
    with pytest.raises(OutOfScope):
        TEACHER.require_teacher("T002")


def test_unlinked_teacher_acts_for_no_one():
    with pytest.raises(OutOfScope):
        user("teacher").require_teacher("T001")


def test_timetabler_may_act_for_any_teacher_coordinators_for_none():
    TIMETABLER.require_teacher("T002")
    for coordinator in (IGCSE, IB):
        with pytest.raises(OutOfScope):
            coordinator.require_teacher("T001")


# ---------------------------------------------------------------- HTTP mapping


@app.get("/_test/grade/{grade}")
def _grade_probe(grade: int, me: Annotated[DemoUser, Depends(current_user)]) -> dict:
    me.require_grade(grade)
    return {"ok": True}


@pytest.fixture
def client():
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_missing_demo_user_header_is_401(client):
    response = client.get("/me")
    assert response.status_code == 401
    assert "X-Demo-User" in response.json()["detail"]


def test_out_of_scope_is_403_with_reason(client):
    app.dependency_overrides[current_user] = lambda: IGCSE
    response = client.get("/_test/grade/11", headers={"X-Demo-User": "igcse_coordinator"})
    assert response.status_code == 403
    assert "grade 11" in response.json()["detail"]


# ---------------------------------------------------------------- against the seeded database


def test_demo_users_lists_the_switcher_users(client, db_status):
    response = client.get("/demo/users")
    assert response.status_code == 200
    usernames = [u["username"] for u in response.json()]
    assert usernames[:3] == ["timetabler", "igcsecoord", "ibcoord"]
    assert {f"teacher0{n}" for n in range(1, 6)} <= set(usernames)


def test_me_returns_the_user_and_scope(client, db_status):
    response = client.get("/me", headers={"X-Demo-User": "ibcoord"})
    assert response.status_code == 200
    assert response.json() == {
        "username": "ibcoord",
        "display_name": "IB Coordinator",
        "role": "ib_coordinator",
        "teacher_code": None,
        "grades": [11, 12],
    }


def test_unknown_demo_user_is_401(client, db_status):
    response = client.get("/me", headers={"X-Demo-User": "nobody"})
    assert response.status_code == 401
