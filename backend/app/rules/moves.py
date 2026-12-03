"""Day 8 set-move rules (BEHAVIOUR.md section 5.2): seats, clashes, course and set sizes.

Each rule reads the snapshot before and after the move. The set-size thresholds are
assumptions (BEHAVIOUR.md section 6), not confirmed school policy.
"""

from dataclasses import dataclass

from app.config import Config
from app.rules.base import Finding, Report, rule
from app.state import SchoolSet, State, Student


@dataclass(frozen=True)
class Move:
    student: Student
    source: SchoolSet
    target: SchoolSet
    before: State
    after: State
    cfg: Config
    # The student's choices after a change of course, checked by the selection rules.
    selection: Report | None = None


def min_size(s: SchoolSet, cfg: Config) -> int:
    # ASSUMPTION: a set's own minimum; the rules.yaml threshold where it has none.
    return s.min_size or cfg.rules.thresholds.set_min_size


@rule("SEAT_AVAILABLE", "move")
def seat_available(m: Move) -> list[Finding]:
    t = m.target
    if m.after.size(t.code) <= t.capacity:
        return []
    return [
        Finding(
            f"{t.code} is full ({m.before.size(t.code)}/{t.capacity}): no seat for {m.student.id}.",
            (m.student.id, t.code),
        )
    ]


def clashes(m: Move) -> list[tuple[str, list[str]]]:
    """The student's other sets that meet in the target set's periods."""
    if m.target.block and m.target.block == m.source.block:
        return []  # same block, same periods: the student was already free (language moves)
    mine = m.after.periods_of_set(m.target.code)
    found = []
    for code in m.after.sets_of_student(m.student.id):
        if code == m.target.code:
            continue
        overlap = sorted(mine & m.after.periods_of_set(code))
        if overlap:
            found.append((code, overlap))
    return found


@rule("MOVE_NO_CLASH", "move")
def move_no_clash(m: Move) -> list[Finding]:
    return [
        Finding(
            f"{m.target.code} clashes with {m.student.id}'s {code} at {', '.join(periods)}.",
            (m.student.id, m.target.code, code, *periods),
        )
        for code, periods in clashes(m)
    ]


@rule("MOVE_SAME_COURSE", "move")
def move_same_course(m: Move) -> list[Finding]:
    if m.source.course == m.target.course or m.selection is None:
        return []
    failed = sorted({v.rule for v in m.selection.violations if v.severity == "hard"})
    if not failed:
        return []
    return [
        Finding(
            f"Moving {m.student.id} from {m.source.course} to {m.target.course} changes course,"
            f" and the new combination fails {', '.join(failed)}.",
            (m.student.id, m.source.code, m.target.code, m.source.course, m.target.course),
        )
    ]


@rule("SET_MIN_SIZE", "move")
def set_min_size(m: Move) -> list[Finding]:
    s, least = m.source, min_size(m.source, m.cfg)
    after = m.after.taught_size(s.code)  # a joint HL/SL pair counts as one class
    if after >= least:
        return []
    other = m.after.partner.get(s.code)
    taught = f" (taught with {other})" if other else ""
    return [
        Finding(
            f"{s.code}{taught} would drop to {after}, below its minimum of {least}.",
            (s.code, other) if other else (s.code,),
        )
    ]


@rule("SET_BALANCE", "move")
def set_balance(m: Move) -> list[Finding]:
    """Flag only a move that widens the gap between parallel sets past the threshold."""
    limit = m.cfg.rules.thresholds.set_balance_max_difference
    found = []
    for course_set in {m.source.course: m.source, m.target.course: m.target}.values():
        parallels = m.after.parallel_sets(course_set)
        if len(parallels) < 2:
            continue
        codes = [p.code for p in parallels]
        before = [m.before.size(c) for c in codes]
        after = [m.after.size(c) for c in codes]
        gap_before, gap_after = max(before) - min(before), max(after) - min(after)
        if gap_after > limit and gap_after > gap_before:
            found.append(
                Finding(
                    f"{course_set.course} sets would differ by {gap_after} students"
                    f" ({', '.join(f'{c} {n}' for c, n in zip(codes, after, strict=True))});"
                    f" the limit is {limit}.",
                    tuple(codes),
                )
            )
    return found
