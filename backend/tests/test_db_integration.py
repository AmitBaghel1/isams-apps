"""Runs against the local Supabase database; skipped when it isn't running."""

import pytest

from app.db import check_db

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

status = check_db()
pytestmark = pytest.mark.skipif(not status.reachable, reason="local Supabase is not running")


def test_snapshot_starts_at_version_1():
    assert check_db().snapshot_version == 1


def test_every_planned_table_exists():
    from app.db import connect

    with connect() as conn:
        rows = conn.execute(
            "select table_name from information_schema.tables where table_schema = 'public'"
        ).fetchall()
    assert EXPECTED_TABLES <= {r[0] for r in rows}
