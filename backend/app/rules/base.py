"""Violations, reports and the rule registry.

A rule is a pure function that returns findings: a plain-English message and the records it
concerns. The engine gives each finding its rule code and severity (from rules.yaml), and
skips rules switched off there.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel

Severity = Literal["hard", "soft", "info"]


@dataclass(frozen=True)
class Finding:
    message: str
    entities: tuple[str, ...]
    # Only where config allows a case to be softer than the rule's usual severity
    # (e.g. 4 HL + 2 SL under four_hl_allowed_with_override).
    severity: Severity | None = None


class Violation(BaseModel):
    rule: str
    severity: Severity
    message: str
    entities: list[str]  # evidence: the records involved (AGENTS.md product rule 1)


class Suggestion(BaseModel):
    kind: str
    detail: str
    entities: list[str]


class Report(BaseModel):
    status: Literal["pass", "warn", "fail"]
    snapshot_version: int
    violations: list[Violation]
    suggestions: list[Suggestion] = []
    total_lessons: int | None = None  # subject selections: worked out here, shown by the screen

    @classmethod
    def of(cls, violations: list[Violation], snapshot_version: int) -> "Report":
        severities = {v.severity for v in violations}
        status = "fail" if "hard" in severities else "warn" if "soft" in severities else "pass"
        return cls(status=status, snapshot_version=snapshot_version, violations=violations)


Rule = Callable[..., list[Finding]]
REGISTRY: dict[str, dict[str, Rule]] = {}  # request kind -> rule code -> rule


def rule(code: str, kind: str) -> Callable[[Rule], Rule]:
    def register(fn: Rule) -> Rule:
        REGISTRY.setdefault(kind, {})[code] = fn
        return fn

    return register
