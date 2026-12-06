"""Deploy 1: sign-in for the live site. With SUPABASE_URL set, the API needs a Supabase token
and maps its email to a demo user through app_users. Tokens here are signed with a throwaway
key that stands in for the project's published signing key."""

import time
from pathlib import Path

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

from app import auth, demo
from app.db import connect
from app.main import app
from app.settings import settings

client = TestClient(app)
KEY = ec.generate_private_key(ec.SECP256R1())
OWNER, TEACHER, STRANGER = "owner@school.test", "teacher@school.test", "nobody@school.test"


def token(email: str, key=KEY, expires_in: int = 3600, aud: str = "authenticated") -> str:
    claims = {"email": email, "aud": aud, "exp": int(time.time()) + expires_in}
    return jwt.encode(claims, key, algorithm="ES256")


def get(path: str, bearer: str | None = None, as_user: str | None = None):
    headers = {}
    if bearer:
        headers["Authorization"] = f"Bearer {bearer}"
    if as_user:
        headers["X-Demo-User"] = as_user
    return client.get(path, headers=headers)


@pytest.fixture
def signed_in(db_status, monkeypatch):
    """Sign-in on, with the owner as timetabler and one teacher on the list."""
    monkeypatch.setattr(settings, "supabase_url", "http://auth.test")
    monkeypatch.setattr(auth, "_signing_key", lambda _token: KEY.public_key())
    with connect() as conn:
        conn.execute(
            "insert into app_users (email, username) values (%s, 'timetabler'), (%s, 'teacher01')",
            (OWNER, TEACHER),
        )
    yield
    with connect() as conn:
        conn.execute("delete from app_users where email = any(%s)", ([OWNER, TEACHER],))


def test_without_a_token_the_api_asks_you_to_sign_in(signed_in):
    assert get("/me").status_code == 401
    assert get("/me", as_user="timetabler").status_code == 401  # the demo header isn't enough
    assert get("/demo/users").status_code == 401
    assert get("/health").status_code == 200  # the badge still works before sign-in


@pytest.mark.parametrize(
    "bad",
    [
        token(OWNER, key=ec.generate_private_key(ec.SECP256R1())),  # another project's key
        token(OWNER, expires_in=-60),
        token(OWNER, aud="anon"),
        "not-a-token",
    ],
)
def test_a_bad_or_expired_token_is_refused(signed_in, bad):
    assert get("/me", bearer=bad).status_code == 401


def test_an_email_not_on_the_list_is_refused(signed_in):
    response = get("/me", bearer=token(STRANGER))
    assert response.status_code == 403 and STRANGER in response.json()["detail"]


def test_a_listed_email_is_its_demo_user_and_case_does_not_matter(signed_in):
    assert get("/me", bearer=token(OWNER.upper())).json()["username"] == "timetabler"
    assert get("/me", bearer=token(TEACHER)).json()["username"] == "teacher01"
    assert get("/demo/users", bearer=token(TEACHER)).status_code == 200


def test_only_the_timetabler_may_switch_demo_user(signed_in):
    assert get("/me", bearer=token(OWNER), as_user="ibcoord").json()["username"] == "ibcoord"
    assert get("/me", bearer=token(TEACHER), as_user="timetabler").status_code == 403
    assert get("/me", bearer=token(TEACHER), as_user="teacher01").status_code == 200


def test_the_audit_log_records_who_signed_in(signed_in, monkeypatch):
    monkeypatch.setattr(demo, "SCHOOL_COPY", Path("/nonexistent/school.json"))  # synthetic
    headers = {"Authorization": f"Bearer {token(OWNER)}"}
    assert client.post("/demo/reset", headers=headers).status_code == 200
    with connect() as conn:
        row = conn.execute(
            "select action, actor, email from audit_log order by id desc limit 1"
        ).fetchone()
    assert row == ("reset", "timetabler", OWNER)


def test_without_supabase_url_the_demo_switcher_still_works(db_status):
    assert settings.supabase_url == ""
    assert get("/me", as_user="ibcoord").json()["username"] == "ibcoord"
    assert get("/demo/users").status_code == 200
