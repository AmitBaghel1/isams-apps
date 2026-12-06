"""Day 14: demo reset and scenario buttons, on the synthetic school."""

from pathlib import Path

from fastapi.testclient import TestClient

from app import demo
from app.db import connect
from app.main import app
from app.state import get_state

client = TestClient(app)


def call(method, path, user="timetabler", **kw):
    return client.request(method, path, headers={"X-Demo-User": user}, **kw)


def test_only_the_timetabler_runs_the_demo_controls(db_status):
    assert call("POST", "/demo/reset", "igcsecoord").status_code == 403
    assert call("POST", "/demo/scenario/1", "teacher01").status_code == 403
    assert call("POST", "/demo/scenario/10").status_code == 404


def test_scenario_buttons_say_who_where_and_what(db_status):
    one = call("POST", "/demo/scenario/1").json()
    assert (one["user"], one["screen"], one["requests"]) == ("teacher01", "requests", [])
    assert any("9CHE-1" in step for step in one["steps"]) and "ROOM_FREE" in one["expect"]
    eight = call("POST", "/demo/scenario/8").json()
    assert eight["student"] == get_state().students_of_set("9L2CHI-2")[0]
    assert any(eight["student"] in step for step in eight["steps"])


def test_reset_restores_snapshot_1_clears_requests_and_keeps_the_audit(db_status, monkeypatch):
    monkeypatch.setattr(demo, "SCHOOL_COPY", Path("/nonexistent/school.json"))  # synthetic
    before = get_state()
    made = call("POST", "/demo/scenario/9").json()["requests"]
    assert len(made) == 2
    assert call("POST", f"/requests/{made[0]}/approve").status_code == 200
    changed = get_state()
    assert changed.version == 2 and changed.lessons != before.lessons

    assert call("POST", "/demo/reset").json() == {"school": "synthetic", "snapshot_version": 1}
    after = get_state()
    assert after.version == 1 and set(after.lessons) == set(before.lessons)
    with connect() as conn:
        assert conn.execute("select count(*) from change_requests").fetchone() == (0,)
        actions = [r[0] for r in conn.execute("select action from audit_log order by id")]
        approved = conn.execute(
            "select request_id from audit_log where action = 'approve' order by id desc"
        ).fetchone()
    assert actions[-1] == "reset" and "approve" in actions  # the audit survives
    assert approved == (None,)  # its link to the deleted request is cleared
    new = call("POST", "/demo/scenario/9").json()["requests"]
    assert new == ["R0001", "R0002"]  # IDs start again
    call("POST", "/demo/reset")
