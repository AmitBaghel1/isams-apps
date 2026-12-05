"""`POST /llm/parse`: plain English in, one structured change or a clarifying question out.

Gemini sees only the records the user may touch. Its reply is validated with Pydantic and
every ID is resolved by code: an ID outside the user's scope is refused (OutOfScope), and
an invented one counts as a bad reply. A bad reply is retried once, then ParseFailed.
"""

from typing import Literal

from pydantic import BaseModel, ValidationError

from app.auth import DemoUser, OutOfScope
from app.config import Config
from app.llm.prompts import PARSE_CONTEXT, PARSE_INSTRUCTIONS, REPLY_SCHEMA
from app.llm.provider import LLMProvider
from app.state import Lesson, State, UnknownRecord
from app.timetable import ChangeRequest, LessonRef, TimetableChange, resolve


class ParseFailed(Exception):
    """The model's reply was unusable twice (HTTP 422)."""


class Reply(BaseModel):
    kind: Literal["change", "question"]
    change: TimetableChange | None = None
    question: str | None = None
    candidates: list[LessonRef] = []


def allowed_lessons(state: State, user: DemoUser) -> list[Lesson]:
    """Lessons the user may ask to change: a teacher's own, or all for the timetabler."""
    if user.role not in ("timetabler", "teacher"):
        raise OutOfScope(f"{user.username} can't request timetable changes")
    teaching = set(state.lesson_periods)
    return sorted(
        (
            x
            for x in state.lessons
            if x.period in teaching
            and state.sets[x.set_code].course != "REG"
            and (user.role == "timetabler" or x.teacher == user.teacher_code)
        ),
        key=lambda x: (x.set_code, x.period),
    )


def prompt(state: State, user: DemoUser, lessons: list[Lesson], text: str) -> str:
    def course(x: Lesson) -> str:
        return state.courses[state.sets[x.set_code].course].name

    return PARSE_CONTEXT.format(
        role=user.role,
        lessons="\n".join(
            f"{x.set_code} | {x.period} | {x.room} | {x.teacher} | {course(x)}" for x in lessons
        ),
        rooms="\n".join(
            f"{r.code} | {r.type} | {r.capacity}"
            for r in sorted(state.rooms.values(), key=lambda r: r.code)
        ),
        periods=", ".join(state.lesson_periods),
        teachers=", ".join(sorted(state.teachers)),
        text=text,
    )


def _without_blanks(raw: str) -> str:
    """Models sometimes send "" for a field that doesn't apply; drop those."""
    import json

    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("the reply isn't a JSON object")
    if isinstance(data.get("change"), dict):
        data["change"] = {k: v for k, v in data["change"].items() if v not in ("", None)}
    return json.dumps(data)


def _checked(state: State, cfg: Config, user: DemoUser, reply: Reply, lessons) -> dict:
    if reply.kind == "change":
        if reply.change is None:
            raise ValueError("a change reply without a change")
        # Code resolves every ID: OutOfScope propagates (403); an unknown ID is a bad reply.
        resolve(state, cfg, user, ChangeRequest(changes=[reply.change]))
        return {"kind": "change", "change": reply.change.model_dump(exclude_none=True)}
    if not (reply.question or "").strip():
        raise ValueError("a question reply without a question")
    mine = {(x.set_code, x.period) for x in lessons}
    candidates = [c.model_dump() for c in reply.candidates if (c.set, c.period) in mine]
    return {"kind": "question", "question": reply.question, "candidates": candidates}


def parse(state: State, cfg: Config, user: DemoUser, text: str, llm: LLMProvider) -> dict:
    lessons = allowed_lessons(state, user)
    context = prompt(state, user, lessons, text)
    problem = None
    for _ in range(2):  # one retry, with the same prompt
        raw = llm.json(PARSE_INSTRUCTIONS, context, REPLY_SCHEMA)
        try:
            reply = Reply.model_validate_json(_without_blanks(raw))
            return _checked(state, cfg, user, reply, lessons)
        except (ValueError, ValidationError, UnknownRecord) as e:  # ValidationError: bad JSON
            problem = e
    raise ParseFailed(f"Couldn't read that request; try rewording it ({problem})")
