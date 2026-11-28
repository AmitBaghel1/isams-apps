"""Database access."""

from dataclasses import dataclass

import psycopg

from app.settings import settings


@dataclass(frozen=True)
class DbStatus:
    reachable: bool
    snapshot_version: int | None


def connect() -> psycopg.Connection:
    # Fail fast rather than hang a request on a slow or locked database.
    return psycopg.connect(
        settings.database_url, connect_timeout=3, options="-c statement_timeout=2000"
    )


def check_db() -> DbStatus:
    """Report whether the database answers, and the current snapshot version."""
    try:
        with connect() as conn:
            row = conn.execute("select version from snapshot where id = 1").fetchone()
    except psycopg.Error:
        return DbStatus(reachable=False, snapshot_version=None)
    return DbStatus(reachable=True, snapshot_version=row[0] if row else None)
