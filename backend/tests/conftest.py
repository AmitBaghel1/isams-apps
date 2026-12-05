import os
from contextlib import contextmanager

import pytest

from app.db import DbStatus, check_db, connect


@pytest.fixture(scope="session")
def db_status() -> DbStatus:
    """The local Supabase database: skip when it's down locally, fail in CI."""
    status = check_db()
    if not status.reachable:
        if os.getenv("CI"):
            pytest.fail("Database not reachable in CI: did `supabase db start` fail?")
        pytest.skip("local Supabase is not running")
    return status


LESSON_COLS = "set_code, period_id, teacher_code, room_code"


@contextmanager
def restored():
    """Put lessons, enrolments, the snapshot version, requests and the audit log back as they
    were. For tests that approve changes (a fixture, or per Hypothesis example)."""
    with connect() as conn:
        lessons = conn.execute(f"select {LESSON_COLS} from lessons").fetchall()
        enrolments = conn.execute("select * from enrolments").fetchall()
        known = [r[0] for r in conn.execute("select id from change_requests").fetchall()]
        audit = conn.execute("select coalesce(max(id), 0) from audit_log").fetchone()
        version = conn.execute("select version from snapshot").fetchone()
    try:
        yield
    finally:
        with connect() as conn:
            conn.execute("set local statement_timeout = 30000")
            conn.execute("delete from change_requests where not (id = any(%s))", (known,))
            conn.execute("delete from audit_log where id > %s", audit)
            conn.execute("delete from lessons")
            with conn.cursor().copy(f"copy lessons ({LESSON_COLS}) from stdin") as cp:
                for row in lessons:
                    cp.write_row(row)
            conn.execute("delete from enrolments")
            with conn.cursor().copy("copy enrolments from stdin") as cp:
                for row in enrolments:
                    cp.write_row(row)
            conn.execute("update snapshot set version = %s", version)


@pytest.fixture
def restore(db_status):
    with restored():
        yield
