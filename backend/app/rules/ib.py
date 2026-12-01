"""Day 6 IB Diploma rules, from ib_groups.yaml and the IB settings in curriculum_2027.yaml."""

from collections import Counter
from itertools import permutations

from app.rules.base import Finding, rule
from app.rules.selection import COMBINED, Selection, other_level
from app.state import Course

IB_LEVELS = ("HL", "SL", "ab_initio")


def _subjects(sel: Selection) -> list[Course]:
    return [c for c in sel.courses() if c.level in IB_LEVELS]


def _assignments(subjects: list[Course], groups: list[int]):
    """Every way to give each required group a different subject that counts for it.

    ESS counts for Group 3 or Group 4, so this tries the possibilities rather than fixing one.
    Yields (chosen per group, the subjects left over).
    """
    for combo in permutations(range(len(subjects)), len(groups)):
        if all(g in subjects[i].ib_groups for g, i in zip(groups, combo, strict=True)):
            yield combo, [s for i, s in enumerate(subjects) if i not in combo]


@rule("IB_SIX_SUBJECTS", "selection")
def six_subjects(sel: Selection) -> list[Finding]:
    if not sel.programme.ib:
        return []
    n, want = len(_subjects(sel)), sel.programme.ib.subjects
    if n == want:
        return []
    return [
        Finding(
            f"{sel.who} has {n} IB subjects; the Diploma needs {want}.",
            sel.entities(*(c.code for c in _subjects(sel))),
        )
    ]


@rule("IB_HL_SL_SPLIT", "selection")
def hl_sl_split(sel: Selection) -> list[Finding]:
    ib = sel.programme.ib
    if not ib:
        return []
    subjects = _subjects(sel)
    hl = sum(c.level == "HL" for c in subjects)
    sl = len(subjects) - hl
    if (hl, sl) == (ib.hl, ib.sl):
        return []
    codes = sel.entities(*(c.code for c in subjects))
    if (hl, sl) == (ib.hl + 1, ib.sl - 1) and ib.four_hl_allowed_with_override:
        # ASSUMPTION (config): 4 HL + 2 SL is allowed with a coordinator's override.
        return [
            Finding(
                f"{sel.who} takes {hl} HL + {sl} SL: allowed with a coordinator's override reason.",
                codes,
                severity="soft",
            )
        ]
    return [
        Finding(
            f"{sel.who} takes {hl} HL + {sl} SL; the Diploma needs {ib.hl} HL + {ib.sl} SL.", codes
        )
    ]


@rule("IB_GROUPS_1_TO_5", "selection")
def groups_1_to_5(sel: Selection) -> list[Finding]:
    if not sel.programme.ib:
        return []
    required = sel.cfg.ib.combination.required_groups
    subjects = _subjects(sel)
    if next(_assignments(subjects, required), None):
        return []
    missing = [g for g in required if not any(g in c.ib_groups for c in subjects)]
    names = sel.cfg.ib.groups
    gap = (
        ", ".join(f"Group {g} ({names[g]})" for g in missing)
        if missing
        else "a separate subject for each of Groups 1-5"
    )
    return [
        Finding(f"{sel.who}'s subjects leave no {gap}.", sel.entities(*(c.code for c in subjects)))
    ]


@rule("IB_SIXTH_SUBJECT", "selection")
def sixth_subject(sel: Selection) -> list[Finding]:
    ib = sel.programme.ib
    combination = sel.cfg.ib.combination
    subjects = _subjects(sel)
    if not ib or len(subjects) != ib.subjects:
        return []
    options = list(_assignments(subjects, combination.required_groups))
    if not options:
        return []  # IB_GROUPS_1_TO_5 already reports it
    if any(
        set(left[0].ib_groups) & set(combination.sixth_subject_from_groups) for _, left in options
    ):
        return []
    sixth = options[0][1][0]
    return [
        Finding(
            f"{sixth.name} can't be the sixth subject: it must come from Group 6, or be"
            " a second subject from Groups 1-4.",
            sel.entities(sixth.code),
        )
    ]


@rule("IB_LEVEL_OFFERED", "selection")
def level_offered(sel: Selection) -> list[Finding]:
    findings = []
    for code in sel.chosen:
        other = other_level(code, sel.state)
        if other:
            only = "SL" if other.level in ("SL", "ab_initio") else "HL"
            findings.append(
                Finding(
                    f"{other.name} is offered at {only} only, not as {code}.", sel.entities(code)
                )
            )
    return findings


@rule("IB_AB_INITIO_PRIOR", "selection")
def ab_initio_prior(sel: Selection) -> list[Finding]:
    return [
        Finding(
            f"{c.name} is for beginners, but {sel.who}'s home language is"
            f" {sel.home_language}: a coordinator must give a reason.",
            sel.entities(c.code),
        )
        for c in _subjects(sel)
        if c.level == "ab_initio" and c.language == sel.home_language
    ]


@rule("IB_SAME_LANG_TWICE", "selection")
def same_language_twice(sel: Selection) -> list[Finding]:
    counts: Counter[str] = Counter()
    for c in _subjects(sel):
        if c.language:
            for lang in COMBINED.get(c.language, {c.language}):
                counts[lang] += 1
    return [
        Finding(
            f"{lang} fills two IB subjects; Groups 1 and 2 need different languages.",
            sel.entities(*(c.code for c in _subjects(sel) if c.language == lang)),
        )
        for lang, n in counts.items()
        if n > 1
    ]
