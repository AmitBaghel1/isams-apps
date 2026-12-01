"""Runs against the local Supabase database (see the db_status fixture in conftest.py)."""

from app.db import connect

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
    "joint_sets",
}


def test_snapshot_starts_at_version_1(db_status):
    assert db_status.snapshot_version == 1


def test_every_planned_table_exists(db_status):
    with connect() as conn:
        rows = conn.execute(
            "select table_name from information_schema.tables where table_schema = 'public'"
        ).fetchall()
    assert EXPECTED_TABLES <= {r[0] for r in rows}
