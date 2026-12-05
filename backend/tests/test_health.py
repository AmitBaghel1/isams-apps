import pytest
from fastapi.testclient import TestClient

from app.db import DbStatus, check_db
from app.main import app
from app.settings import settings


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "")  # day 13: no LLM unless a key is set
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_health_reports_db_ok_and_snapshot_version(client):
    app.dependency_overrides[check_db] = lambda: DbStatus(reachable=True, snapshot_version=1)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "db": "ok", "snapshot_version": 1, "llm": False}


def test_health_still_answers_when_db_is_down(client):
    app.dependency_overrides[check_db] = lambda: DbStatus(reachable=False, snapshot_version=None)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "db": "down",
        "snapshot_version": None,
        "llm": False,
    }


def test_cors_allows_the_local_web_app(client):
    app.dependency_overrides[check_db] = lambda: DbStatus(reachable=True, snapshot_version=1)

    response = client.get("/health", headers={"Origin": "http://localhost:3000"})

    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"


def test_health_says_when_the_llm_is_set_up(client, monkeypatch):
    app.dependency_overrides[check_db] = lambda: DbStatus(reachable=True, snapshot_version=1)
    monkeypatch.setattr(settings, "gemini_api_key", "test-key")

    assert client.get("/health").json()["llm"] is True
