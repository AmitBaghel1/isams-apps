"""Day 13: the LLM endpoints, with a fake provider (CI never calls Gemini).

Each test checks what code does with the model's reply: scope, retries, and that explain
never passes on a record the report doesn't name.
"""

import json
import re

import pytest
from fastapi.testclient import TestClient

from app.llm import provider as llm
from app.main import app
from app.settings import settings

client = TestClient(app)


class Fake:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.prompts: list[str] = []

    def json(self, instructions, prompt, schema):
        self.prompts.append(prompt)
        reply = self.replies.pop(0)
        return reply if isinstance(reply, str) else json.dumps(reply)

    def text(self, instructions, prompt):
        self.prompts.append(prompt)
        return self.replies.pop(0)


@pytest.fixture
def fake():
    def use(*replies):
        found = Fake(*replies)
        app.dependency_overrides[llm.get_provider] = lambda: found
        return found

    yield use
    app.dependency_overrides.clear()


def parse(text, user="teacher01"):
    return client.post("/llm/parse", json={"text": text}, headers={"X-Demo-User": user})


def change(**fields):
    return {"kind": "change", "change": fields}


ROOM = {"type": "room_change", "set": "9CHE-1", "period": "B-MON-P2", "room": "L18"}


def test_a_request_becomes_a_change_from_the_users_own_lessons(db_status, fake):
    model = fake(change(**ROOM, to_period="", teacher=""))
    found = parse("Move my Monday week B period 2 chemistry to L18")
    assert found.status_code == 200, found.text
    assert found.json() == {"kind": "change", "change": ROOM}
    context = model.prompts[0]
    lessons = context.split("Lessons (set | period | room | teacher | course):\n")[1]
    lessons = lessons.split("\nRooms")[0].splitlines()
    assert lessons and all(" | T162 | " in line for line in lessons)  # teacher01 only
    assert "9CHE-1 | B-MON-P2 | L01 | T162 | Chemistry" in context
    assert not re.search(r"\bS\d{4}\b", context)  # never a student ID


def test_another_teachers_lesson_is_refused_in_code(db_status, fake):
    fake(change(type="room_change", set="11ECOHL-1", period="A-TUE-P5", room="L18"))
    found = parse("Move 11ECOHL-1 on Tuesday to L18")
    assert found.status_code == 403 and "T073" in found.json()["detail"]


def test_an_invented_room_is_retried_once(db_status, fake):
    model = fake(change(**ROOM | {"room": "Z99"}), change(**ROOM))
    assert parse("to the lab").json()["change"] == ROOM
    assert len(model.prompts) == 2 and model.prompts[0] == model.prompts[1]


def test_two_bad_replies_fail_with_parse_failed(db_status, fake):
    model = fake("not json", change(**ROOM | {"set": "9XYZ-9"}))
    found = parse("something")
    assert found.status_code == 422 and len(model.prompts) == 2


def test_a_question_keeps_only_the_users_own_lessons_as_candidates(db_status, fake):
    fake(
        {
            "kind": "question",
            "question": "Which chemistry lesson?",
            "candidates": [
                {"set": "9CHE-1", "period": "B-MON-P2"},
                {"set": "11ECOHL-1", "period": "A-TUE-P5"},  # teacher02's
            ],
        }
    )
    found = parse("move my chemistry").json()
    assert found["question"] == "Which chemistry lesson?"
    assert found["candidates"] == [{"set": "9CHE-1", "period": "B-MON-P2"}]


def test_coordinators_cant_parse_timetable_changes(db_status, fake):
    fake(change(**ROOM))
    assert parse("move 9CHE-1", "igcsecoord").status_code == 403


def test_without_a_key_the_llm_answers_503(db_status, monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "")
    assert parse("anything").status_code == 503
    assert client.get("/health").json()["llm"] is False


# ---------------------------------------------------------------- explain


def _report():
    found = client.post(
        "/requests/validate",
        json={"changes": [ROOM | {"room": "L02"}]},
        headers={"X-Demo-User": "teacher01"},
    )
    return found.json()  # fails ROOM_FREE: L02 is booked by 9CHE-2; L18-L20 suggested


def explain(report):
    found = client.post(
        "/llm/explain", json={"report": report}, headers={"X-Demo-User": "teacher01"}
    )
    assert found.status_code == 200, found.text
    return found.json()


def test_explain_passes_on_a_reply_that_stays_inside_the_report(db_status, fake):
    report = _report()
    text = "L02 is taken by 9CHE-2 at B-MON-P2 [ROOM_FREE]. L18 is free then."
    fake(text)
    assert explain(report) == {"text": text, "source": "llm"}


@pytest.mark.parametrize(
    "text",
    [
        "L02 is taken [ROOM_FREE]. Try L05 instead.",  # a room the report doesn't name
        "L02 is taken [ROOM_FREE]. Move it to A-FRI-P4.",  # a period it doesn't name
        "L02 is taken [ROOM_CAPACITY].",  # a rule it doesn't have
    ],
)
def test_explain_discards_a_reply_that_names_anything_else(db_status, fake, text):
    report = _report()
    fake(text)
    found = explain(report)
    assert found["source"] == "rules"
    assert found["text"] == " ".join(v["message"] for v in report["violations"])
