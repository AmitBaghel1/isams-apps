"""Day 9 placement rules (BEHAVIOUR.md section 5.3): the seat, clash and balance rules of
set moves, checked for a whole set combination at once. Same codes and severities as moves.
"""

from dataclasses import dataclass
from itertools import combinations

from app.config import Config
from app.rules.base import Finding, rule
from app.state import State


@dataclass(frozen=True)
class Placement:
    who: str  # a student ID, or "This student"
    sets: tuple[str, ...]  # the student's sets after placement
    joining: frozenset[str]  # the sets they join (not already in)
    state: State  # before the placement
    cfg: Config

    def after(self, code: str) -> int:
        return self.state.size(code) + (code in self.joining)


@rule("SEAT_AVAILABLE", "placement")
def seats(p: Placement) -> list[Finding]:
    return [
        Finding(f"{code} is full ({p.state.size(code)}/{cap}): no seat for {p.who}.", (code,))
        for code in sorted(p.joining)
        if p.after(code) > (cap := p.state.sets[code].capacity)
    ]


@rule("MOVE_NO_CLASH", "placement")
def no_clash(p: Placement) -> list[Finding]:
    found = []
    for a, b in combinations(sorted(p.sets), 2):
        overlap = sorted(p.state.periods_of_set(a) & p.state.periods_of_set(b))
        if overlap:
            found.append(
                Finding(f"{a} and {b} both meet at {', '.join(overlap)}.", (a, b, *overlap))
            )
    return found


@rule("SET_BALANCE", "placement")
def balance(p: Placement) -> list[Finding]:
    """A set the student joins widens the gap between parallel sets past the threshold."""
    limit = p.cfg.rules.thresholds.set_balance_max_difference
    found = []
    for code in sorted(p.joining):
        parallels = [s.code for s in p.state.balance_group(p.state.sets[code])]
        if len(parallels) < 2:
            continue
        before = [p.state.size(c) for c in parallels]
        after = [p.after(c) for c in parallels]
        gap_before, gap_after = max(before) - min(before), max(after) - min(after)
        if gap_after > limit and gap_after > gap_before:
            found.append(
                Finding(
                    f"Joining {code} puts {gap_after} students between its parallel sets;"
                    f" the limit is {limit}.",
                    tuple(parallels),
                )
            )
    return found
