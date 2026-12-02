"""Demo users and scope.

The role switcher is a demo mechanism for a localhost demonstration, not production
authentication: whoever sends `X-Demo-User` is that user. The backend still enforces the
user's role and scope on every request, so screens can't reach data their role may not see.
"""

from dataclasses import dataclass
from typing import Annotated

from fastapi import Header

from app.db import connect


class UnknownUser(Exception):
    """No demo user, or an unrecognised one, on the request (HTTP 401)."""


class OutOfScope(Exception):
    """The demo user's role or scope doesn't cover the requested record (HTTP 403)."""


@dataclass(frozen=True)
class DemoUser:
    username: str
    display_name: str
    role: str  # timetabler | igcse_coordinator | ib_coordinator | teacher
    teacher_code: str | None
    grades: tuple[int, ...]  # grades a coordinator covers

    def require_grade(self, grade: int) -> None:
        """Student and set data: the timetabler sees all grades; coordinators their own."""
        if self.role == "timetabler" or grade in self.grades:
            return
        raise OutOfScope(f"{self.username} can't access grade {grade} records")

    def require_selection_approver(self, grade: int) -> None:
        """Subject selections: the coordinator for the grade; for G7-8, which has no
        coordinator, the timetabler (decision of 2 Dec 2026)."""
        if self.role.endswith("_coordinator") and grade in self.grades:
            return
        if self.role == "timetabler" and grade in (7, 8):
            return
        raise OutOfScope(f"{self.username} can't approve grade {grade} subject selections")

    def require_teacher(self, teacher_code: str) -> None:
        """Acting on a teacher's lessons: the timetabler, or that teacher themself."""
        if self.role == "timetabler":
            return
        if self.role == "teacher" and self.teacher_code == teacher_code:
            return
        raise OutOfScope(f"{self.username} can't act on teacher {teacher_code}'s lessons")


_COLUMNS = "username, display_name, role, teacher_code, grades"


def _to_user(row: tuple) -> DemoUser:
    username, display_name, role, teacher_code, grades = row
    return DemoUser(username, display_name, role, teacher_code, tuple(grades))


def list_demo_users() -> list[DemoUser]:
    with connect() as conn:
        rows = conn.execute(
            f"select {_COLUMNS} from demo_users"
            " order by array_position(array['timetabler', 'igcse_coordinator',"
            " 'ib_coordinator', 'teacher'], role), username"
        ).fetchall()
    return [_to_user(row) for row in rows]


def current_user(x_demo_user: Annotated[str | None, Header()] = None) -> DemoUser:
    """FastAPI dependency: the demo user named by the X-Demo-User header."""
    if not x_demo_user:
        raise UnknownUser("Choose a demo user: the X-Demo-User header is missing")
    with connect() as conn:
        row = conn.execute(
            f"select {_COLUMNS} from demo_users where username = %s", (x_demo_user,)
        ).fetchone()
    if row is None:
        raise UnknownUser(f"Unknown demo user: {x_demo_user}")
    return _to_user(row)
