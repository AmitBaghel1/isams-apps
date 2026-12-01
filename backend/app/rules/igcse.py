"""Day 6 IGCSE rules: pathway sciences and the option rules from curriculum_2027.yaml."""

from collections import Counter

from app.rules.base import Finding, rule
from app.rules.selection import Selection

SCIENCES = {"Biology", "Chemistry", "Physics", "Coordinated Sciences (double award)"}


def _igcse(sel: Selection) -> bool:
    return sel.programme_code in ("IGCSE_A", "IGCSE_B")


def _options_slot(sel: Selection):
    return next(c for c in sel.programme.components if c.name == "Options")


def _option_courses(sel: Selection):
    menu = set(_options_slot(sel).options or [])
    return [c for c in sel.courses() if c.name in menu]


@rule("IGCSE_PATHWAY_SCIENCE", "selection")
def pathway_science(sel: Selection) -> list[Finding]:
    """Sciences are fixed by the pathway; a chosen science from the other pathway is wrong."""
    if not _igcse(sel):
        return []
    own = {c.name for c in sel.programme.components if c.name in SCIENCES}
    pathway = "A" if sel.programme_code == "IGCSE_A" else "B"
    return [
        Finding(
            f"{c.name} isn't part of Pathway {pathway}, which takes {', '.join(sorted(own))}.",
            sel.entities(c.code),
        )
        for c in sel.courses()
        if c.name in SCIENCES and c.name not in own
    ]


@rule("IGCSE_OPTION_COUNT", "selection")
def option_count(sel: Selection) -> list[Finding]:
    if not _igcse(sel):
        return []
    picks = _options_slot(sel).picks
    chosen = _option_courses(sel)
    if len(chosen) == picks:
        return []
    pathway = "A" if sel.programme_code == "IGCSE_A" else "B"
    return [
        Finding(
            f"{sel.who} has {len(chosen)} options; Pathway {pathway} takes {picks}.",
            sel.entities(*(c.code for c in chosen)),
        )
    ]


@rule("IGCSE_OPT1_HUMANITY", "selection")
def opt1_humanity(sel: Selection) -> list[Finding]:
    """Decision of 1 Dec 2026: at least one option is a Humanity. Enrolments don't record
    which option was chosen first, so the rule doesn't depend on order."""
    if not _igcse(sel) or not sel.programme.option_rules:
        return []
    humanities = sel.programme.option_rules.first_from
    chosen = _option_courses(sel)
    if any(c.name in humanities for c in chosen):
        return []
    return [
        Finding(
            f"{sel.who}'s options include no Humanity; one option must be {', '.join(humanities)}.",
            sel.entities(*(c.code for c in chosen)),
        )
    ]


@rule("IGCSE_OPT_ALLOWED", "selection")
def opt_allowed(sel: Selection) -> list[Finding]:
    """Every chosen course is a language, a pathway science or an allowed option."""
    if not _igcse(sel) or not sel.programme.option_rules:
        return []
    rules = sel.programme.option_rules
    allowed = set(rules.first_from) | set(rules.later_from) | SCIENCES
    igcse_course = {"IGCSE_A", "IGCSE_B"}
    return [
        Finding(f"{c.name} ({c.code}) isn't an IGCSE option.", sel.entities(c.code))
        for c in sel.courses()
        if not c.language and (c.name not in allowed or not set(c.programme_codes) & igcse_course)
    ]


@rule("IGCSE_NO_DUPLICATE", "selection")
def no_duplicate(sel: Selection) -> list[Finding]:
    if not _igcse(sel):
        return []
    counts = Counter(c.name for c in sel.courses())
    return [
        Finding(f"{name} is chosen {n} times.", sel.entities(name))
        for name, n in counts.items()
        if n > 1
    ]
