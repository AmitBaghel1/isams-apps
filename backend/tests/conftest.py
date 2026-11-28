import os

import pytest

from app.db import DbStatus, check_db


@pytest.fixture(scope="session")
def db_status() -> DbStatus:
    """The local Supabase database: skip when it's down locally, fail in CI."""
    status = check_db()
    if not status.reachable:
        if os.getenv("CI"):
            pytest.fail("Database not reachable in CI: did `supabase db start` fail?")
        pytest.skip("local Supabase is not running")
    return status
