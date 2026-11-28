"""Runs against the local Supabase database.

Locally these tests skip when Supabase isn't running. In CI (the CI env var is set) they fail
instead, so a broken migration can't pass unnoticed.
"""

import os

import pytest

from app.db import DbStatus, check_db, connect

EXPECTED_TABLES = {
    "programmes",
    "courses",
    "languages",
    "selection_slots",
    "periods",
    "rooms",
    "teachers",
    "blocks",
    "sets",
    "lessons",
    "students",
    "enrolments",
    "change_requests",
    "audit_log",
    "snapshot",
    "student_selections",
    "demo_users",
    "change_list",
}


@pytest.fixture(scope="module")
def db_status() -> DbStatus:
    status = check_db()
    if not status.reachable:
        if os.getenv("CI"):
            pytest.fail("Database not reachable in CI: did `supabase db start` fail?")
        pytest.skip("local Supabase is not running")
    return status


def test_snapshot_starts_at_version_1(db_status):
    assert db_status.snapshot_version == 1


def test_every_planned_table_exists(db_status):
    with connect() as conn:
        rows = conn.execute(
            "select table_name from information_schema.tables where table_schema = 'public'"
        ).fetchall()
    assert EXPECTED_TABLES <= {r[0] for r in rows}
