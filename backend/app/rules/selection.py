"""Day 5 subject-selection rules: lesson total, the language slot, languages, FC and EAL.

Each rule takes a Selection and returns findings. Messages are plain English for staff.
"""

import re
from dataclasses import dataclass, replace

from app.config import Config, Programme
from app.rules.base import Finding, rule
from app.state import Course, State

LANGUAGE_SLOTS = ("Language", "Additional Language")
SCPR = ("SC", "PR")
# Decision of 1 Dec 2026 (provisional): the combined Indonesian/Malay set counts as Malay.
COMBINED = {"Indonesian/Malay": {"Indonesian", "Malay"}}


@dataclass(frozen=True)
class Selection:
    """A subject choice resolved against the snapshot and the curriculum."""

    who: str  # a student ID, or "This student" for a hypothetical one
    grade: int
    residency: str
    mtl_status: str
    home_language: str | None
    programme_code: str
    programme: Programme
    choices: dict
    chosen: tuple[str, ...]  # course codes
    eal: bool
    state: State
    cfg: Config

    def courses(self) -> list[Course]:
        """The chosen courses. An IB course at a level that isn't offered stands in at the
        level asked for, so only IB_LEVEL_OFFERED reports it, not every rule that counts."""
        found = []
        for code in self.chosen:
            if code in self.state.courses:
                found.append(self.state.courses[code])
            elif (other := other_level(code, self.state)) and self.programme.ib:
                level = code.rsplit("-", 1)[1]
                lessons = (
                    self.programme.ib.hl_lessons if level == "HL" else self.programme.ib.sl_lessons
                )
                found.append(replace(other, code=code, level=level, lessons=lessons))
        return found

    def entities(self, *more: str) -> tuple[str, ...]:
        base = (self.who,) if self.who != "This student" else ()
        return (*base, *more)


def other_level(code: str, state: State) -> Course | None:
    """For an IB code at a level that isn't offered: the same course at the other level."""
    m = re.fullmatch(r"(IB-[A-Z]+)-(HL|SL)", code)
    if not m or code in state.courses:
        return None
    return state.courses.get(f"{m[1]}-{'SL' if m[2] == 'HL' else 'HL'}")


def _languages(courses: list[Course]) -> set[str]:
    spoken: set[str] = set()
    for c in courses:
        if c.language:
            spoken |= COMBINED.get(c.language, {c.language})
    return spoken


def lesson_total(sel: Selection) -> int:
    """Lessons per cycle: the fixed subjects, the chosen courses, and EAL in place of what
    it replaces. The screen shows this number; it never adds lessons up itself."""
    fixed = {c.name: c.lessons * c.picks for c in sel.programme.components if not c.options}
    total = sum(fixed.values()) + sum(c.lessons for c in sel.courses())
    if sel.eal and sel.programme.eal:
        total += sel.programme.eal.lessons - sum(
            fixed.get(n, 0) for n in sel.programme.eal.replaces
        )
    return total


@rule("SEL_TOTAL_50", "selection")
def total_50(sel: Selection) -> list[Finding]:
    cycle = sel.cfg.curriculum.cycle_lessons
    total = lesson_total(sel)
    # ASSUMPTION (1 Dec 2026): a 4th HL's extra lessons replace study periods.
    study = next((c.lessons for c in sel.programme.components if c.name == "Study periods"), 0)
    if total == cycle or (sel.programme.ib and cycle < total <= cycle + study):
        return []
    return [
        Finding(f"{sel.who} has {total} lessons per cycle, not {cycle}.", sel.entities(*sel.chosen))
    ]


@rule("SEL_ONE_LANGUAGE", "selection")
def one_language(sel: Selection) -> list[Finding]:
    slot = next((c.name for c in sel.programme.components if c.name in LANGUAGE_SLOTS), None)
    if slot is None:
        return []  # IB languages are checked by the IB rules (day 6)
    value = sel.choices.get(slot)
    codes = [value] if isinstance(value, str) else value if isinstance(value, list) else []
    languages = [c for c in codes if c in sel.state.courses and sel.state.courses[c].language]
    if len(languages) == 1:
        return []
    picked = f"{len(languages)} languages" if languages else "no language"
    return [
        Finding(
            f"{sel.who} has {picked} in the {slot} slot; exactly one is required.",
            sel.entities(*codes),
        )
    ]


@rule("SEL_COURSE_RUNS", "selection")
def course_runs(sel: Selection) -> list[Finding]:
    findings = []
    for code in sel.chosen:
        if other_level(code, sel.state):
            continue  # IB_LEVEL_OFFERED explains it
        if code not in sel.state.courses:
            findings.append(Finding(f"{code} is not a course in this school.", (code,)))
        elif not sel.state.sets_of_course(code):
            name = sel.state.courses[code].name
            findings.append(Finding(f"{name} ({code}) has no set this year.", (code,)))
    return findings


@rule("LANG_MTL_SCPR", "selection")
def mtl_scpr(sel: Selection) -> list[Finding]:
    if sel.residency not in SCPR:
        return []
    langs = sel.cfg.languages
    allowed = set(langs.mtl)
    if sel.mtl_status == "MTL-in-lieu":
        allowed |= set(langs.mtl_in_lieu)
    if _languages(sel.courses()) & allowed:
        return []
    takes = ", ".join(sorted(_languages(sel.courses()))) or "no language"
    return [
        Finding(
            f"{sel.who} is {sel.residency} and takes {takes}: Singapore Citizens and PRs"
            f" must take an approved Mother Tongue ({', '.join(sorted(allowed))}).",
            sel.entities(*(c.code for c in sel.courses() if c.language)),
        )
    ]


@rule("LANG_HOME_ELIGIBLE", "selection")
def home_eligible(sel: Selection) -> list[Finding]:
    eligible = (
        sel.mtl_status == "MTL-in-lieu"
        or sel.home_language not in sel.cfg.languages.school_languages
    )
    if eligible:
        return []
    return [
        Finding(
            f"{sel.who} isn't eligible for {c.name} ({c.code}): the Home Languages"
            " Programme needs an approved MTL-in-lieu or a home language not taught"
            " in school.",
            sel.entities(c.code),
        )
        for c in sel.courses()
        if c.language_type == "home_language_programme"
    ]


@rule("LANG_FEE_FLAG", "selection")
def fee_flag(sel: Selection) -> list[Finding]:
    if not sel.cfg.languages.home_language_programme.fee_applies:
        return []
    return [
        Finding(
            f"{c.name} ({c.code}) is part of the Home Languages Programme:"
            " additional fees apply. Confirm with the family.",
            sel.entities(c.code),
        )
        for c in sel.courses()
        if c.language_type == "home_language_programme"
    ]


@rule("FC_ONE_ART", "selection")
def fc_one_art(sel: Selection) -> list[Finding]:
    if sel.programme_code != "FC":
        return []
    arts = next((c.options or [] for c in sel.programme.components if c.name == "The Arts"), [])
    chosen = [c for c in sel.courses() if c.name in arts]
    if len(chosen) == 1:
        return []
    return [
        Finding(
            f"{sel.who} has {len(chosen)} Arts subjects; the Foundation Course needs"
            f" exactly one of {', '.join(arts)}.",
            sel.entities(*(c.code for c in chosen)),
        )
    ]


@rule("FC_SCPR_LANG_EXAM", "selection")
def fc_scpr_exam(sel: Selection) -> list[Finding]:
    if sel.programme_code != "FC" or sel.residency not in SCPR:
        return []
    return [
        Finding(
            f"{sel.who} is {sel.residency}: they must sit the Additional Language exam"
            " at the end of the Foundation Course.",
            sel.entities(),
        )
    ]


@rule("EAL_REPLACES", "selection")
def eal_replaces(sel: Selection) -> list[Finding]:
    if not sel.eal or sel.programme.eal:
        return []
    return [Finding(f"EAL isn't offered in {sel.programme.name}.", sel.entities())]
