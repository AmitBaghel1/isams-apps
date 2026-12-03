"""The rules engine: the only authority on whether a request is valid (AGENTS.md)."""

from app.config import Config
from app.rules import (  # noqa: F401  (registers the rules)
    ib,
    igcse,
    moves,
    placement,
    selection,
    timetable,
)
from app.rules.base import REGISTRY, Report, Violation
from app.rules.selection import Selection, lesson_total
from app.selections import SelectionRequest
from app.state import State, UnknownRecord


def run(kind: str, subject, cfg: Config, snapshot_version: int) -> Report:
    """Run every enabled rule of a kind; severity comes from rules.yaml."""
    violations = []
    for code, fn in REGISTRY.get(kind, {}).items():
        setting = cfg.rules.rules.get(code)
        if setting is None or not setting.enabled:
            continue
        violations += [
            Violation(
                rule=code,
                severity=f.severity or setting.severity,
                message=f.message,
                entities=list(f.entities),
            )
            for f in fn(subject)
        ]
    return Report.of(violations, snapshot_version)


def resolve_selection(state: State, cfg: Config, request: SelectionRequest) -> Selection:
    programme = cfg.curriculum.programmes.get(request.programme)
    if programme is None:
        raise UnknownRecord(f"Unknown programme: {request.programme}")
    if request.student_id is not None:
        s = state.students.get(request.student_id)
        if s is None:
            raise UnknownRecord(f"Unknown student: {request.student_id}")
        who, grade, residency, mtl, home = s.id, s.grade, s.residency, s.mtl_status, s.home_language
    else:
        assert request.student
        p = request.student
        who, grade, residency, mtl, home = (
            "This student",
            p.grade,
            p.residency,
            p.mtl_status,
            p.home_language,
        )
    return Selection(
        who,
        grade,
        residency,
        mtl,
        home,
        request.programme,
        programme,
        request.choices,
        tuple(request.chosen_codes()),
        request.eal,
        state,
        cfg,
    )


def validate_selection(state: State, cfg: Config, request: SelectionRequest) -> Report:
    sel = resolve_selection(state, cfg, request)
    report = run("selection", sel, cfg, state.version)
    report.total_lessons = lesson_total(sel)
    return report
