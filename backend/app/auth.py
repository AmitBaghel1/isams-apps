"""Demo users, sign-in and scope.

Without SUPABASE_URL (localhost, CI) the role switcher is a demo mechanism, not
authentication: whoever sends `X-Demo-User` is that user. With it (the live site, Deploy 1),
every request needs a Supabase sign-in token; its email maps to a demo user through
app_users, and only a signed-in timetabler may switch to another demo user. Either way the
backend enforces the user's role and scope on every request.
"""

from dataclasses import dataclass, replace
from typing import Annotated

import jwt
from fastapi import Header

from app.db import connect
from app.settings import settings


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
    email: str | None = None  # who signed in (Deploy 1); None with the demo switcher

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


def _demo_user(username: str | None) -> DemoUser:
    if not username:
        raise UnknownUser("Choose a demo user: the X-Demo-User header is missing")
    with connect() as conn:
        row = conn.execute(
            f"select {_COLUMNS} from demo_users where username = %s", (username,)
        ).fetchone()
    if row is None:
        raise UnknownUser(f"Unknown demo user: {username}")
    return _to_user(row)


_jwks: jwt.PyJWKClient | None = None


def _signing_key(token: str):
    """The Supabase project's public key for this token (fetched once, then cached)."""
    global _jwks
    if _jwks is None:
        _jwks = jwt.PyJWKClient(f"{settings.supabase_url}/auth/v1/.well-known/jwks.json")
    return _jwks.get_signing_key_from_jwt(token).key


def signed_in_email(authorization: Annotated[str | None, Header()] = None) -> str | None:
    """FastAPI dependency: the signed-in email, or None when sign-in is off."""
    if not settings.supabase_url:
        return None
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise UnknownUser("Sign in first")
    try:
        # No issuer check: the API may reach Supabase by another host name than the one in
        # the token; the project's own signing key already proves where it came from.
        claims = jwt.decode(
            token, _signing_key(token), algorithms=["ES256", "RS256"], audience="authenticated"
        )
    except jwt.PyJWTError as e:
        raise UnknownUser("Your sign-in isn't valid or has expired: sign in again") from e
    email = claims.get("email")
    if not email:
        raise UnknownUser("Your sign-in has no email address: sign in again")
    return email.lower()


def current_user(
    x_demo_user: Annotated[str | None, Header()] = None,
    authorization: Annotated[str | None, Header()] = None,
) -> DemoUser:
    """FastAPI dependency: the demo user for this request (see the module docstring)."""
    email = signed_in_email(authorization)
    if email is None:
        return _demo_user(x_demo_user)
    with connect() as conn:
        row = conn.execute(
            f"select {_COLUMNS} from app_users join demo_users using (username) where email = %s",
            (email,),
        ).fetchone()
    if row is None:
        raise OutOfScope(f"{email} isn't on the sign-in list")
    me = _to_user(row)
    if x_demo_user and x_demo_user != me.username:
        if me.role != "timetabler":
            raise OutOfScope("Only the timetabler can switch demo users")
        me = _demo_user(x_demo_user)
    return replace(me, email=email)
