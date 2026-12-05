"""`POST /llm/explain`: a report in two or three plain sentences.

Code checks the reply: if it names a set, room, period, teacher or student that isn't in
the report, or cites a rule the report doesn't have, it's discarded and the rule messages
are shown instead.
"""

import json
import re

from app.llm.prompts import EXPLAIN_CONTEXT, EXPLAIN_INSTRUCTIONS
from app.llm.provider import LLMProvider
from app.rules.base import Report
from app.state import State

_TOKEN = re.compile(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*")
_CITED = re.compile(r"\[([A-Z0-9_]+)\]")


def fallback(report: Report) -> str:
    return " ".join(v.message for v in report.violations) or "Passes every rule."


def strays(state: State, report: Report, text: str) -> set[str]:
    """Records or rules the text mentions that the report doesn't."""
    known = (
        set(state.sets)
        | set(state.rooms)
        | set(state.teachers)
        | set(state.students)
        | {x.period for x in state.lessons}
    )
    in_report = set(_TOKEN.findall(json.dumps(report.model_dump())))
    records = {t for t in _TOKEN.findall(text) if t in known and t not in in_report}
    rules = set(_CITED.findall(text)) - {v.rule for v in report.violations}
    return records | rules


def explain(state: State, report: Report, llm: LLMProvider) -> dict:
    context = EXPLAIN_CONTEXT.format(report=json.dumps(report.model_dump(), indent=1))
    text = llm.text(EXPLAIN_INSTRUCTIONS, context).strip()
    if not text or strays(state, report, text):
        return {"text": fallback(report), "source": "rules"}
    return {"text": text, "source": "llm"}
