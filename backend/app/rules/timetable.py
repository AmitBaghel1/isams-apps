"""Day 10 timetable-change rules (BEHAVIOUR.md section 5.4): rooms, teachers, students, sets
and swaps. Every rule reads the trial copy with all of the request's changes applied, so a
swap is checked as one change (SWAP_ATOMIC). Thresholds are assumptions (BEHAVIOUR.md 6).
"""

from collections import Counter, defaultdict
from dataclasses import dataclass

from app.config import Config
from app.rules.base import Finding, rule
from app.state import FREE_TIME, NO_ROOM, Lesson, State


@dataclass(frozen=True)
class Edit:
    kind: str  # room_change | lesson_move | lesson_swap | reassign
    lessons: tuple[tuple[Lesson, Lesson], ...]  # (before, after), joint partner included


@dataclass(frozen=True)
class Trial:
    before: State
    after: State
    edits: tuple[Edit, ...]
    moved: tuple[tuple[Lesson, Lesson], ...]  # each changed lesson: (original, final)
    cfg: Config


def _day(period: str) -> str:
    return period.rsplit("-", 1)[0]  # A-MON-P3 -> A-MON


def _class(state: State, code: str) -> set[str]:
    """A set and the set taught with it (a joint IB HL/SL pair is one class)."""
    other = state.partner.get(code)
    return {code, other} if other else {code}


def _once(pairs, key):
    """One pair per key: a joint pair's two lesson rows are one lesson for room checks."""
    seen = set()
    for before, after in pairs:
        if key(after) not in seen:
            seen.add(key(after))
            yield before, after


# ---------------------------------------------------------------- rooms


@rule("ROOM_FREE", "timetable")
def room_free(t: Trial) -> list[Finding]:
    found = []
    for _, new in _once(t.moved, lambda x: (x.room, x.period)):
        if new.room == NO_ROOM:
            continue  # not a real room: any number of roomless lessons can share it
        mine = _class(t.after, new.set_code)
        others = sorted(
            {
                x.set_code
                for x in t.after.lessons_at(new.period)
                if x.room == new.room and x.set_code not in mine
            }
        )
        if others:
            found.append(
                Finding(
                    f"{new.room} is booked at {new.period} by {', '.join(others)}.",
                    (new.room, new.period, new.set_code, *others),
                )
            )
    return found


@rule("ROOM_CAPACITY", "timetable")
def room_capacity(t: Trial) -> list[Finding]:
    found = []
    for old, new in _once(t.moved, lambda x: (x.room, x.period)):
        if old.room == new.room:
            continue
        mine = _class(t.after, new.set_code)
        size = sum(
            t.after.size(x.set_code)
            for x in t.after.lessons_at(new.period)
            if x.room == new.room and x.set_code in mine
        )
        cap = t.after.rooms[new.room].capacity
        if size > cap:
            found.append(
                Finding(
                    f"{new.room} seats {cap}; {new.set_code} has {size} students.",
                    (new.room, new.set_code, new.period),
                )
            )
    return found


@rule("ROOM_TYPE", "timetable")
def room_type(t: Trial) -> list[Finding]:
    """Hard for specialist courses (rules.yaml specialist_rooms); soft for any other course
    leaving its usual type of room (ASSUMPTION)."""
    specialist = t.cfg.rules.thresholds.specialist_rooms
    found = []
    for old, new in _once(t.moved, lambda x: (x.room, x.period)):
        if old.room == new.room:
            continue
        s = t.after.sets[new.set_code]
        category = t.after.courses[s.course].category
        kind = t.after.rooms[new.room].type
        allowed = specialist.get(category)
        if allowed and kind not in allowed:
            found.append(
                Finding(
                    f"{s.code} ({category}) needs a {' or '.join(allowed)} room;"
                    f" {new.room} is {kind}.",
                    (s.code, new.room, new.period),
                    severity="hard",
                )
            )
        elif not allowed and s.room and kind != (usual := t.after.rooms[s.room].type):
            found.append(
                Finding(
                    f"{s.code} usually uses a {usual} room; {new.room} is {kind}.",
                    (s.code, new.room, new.period),
                    severity="soft",
                )
            )
    return found


# ---------------------------------------------------------------- teachers


def _teacher_moved(t: Trial):
    return [(o, n) for o, n in t.moved if (o.period, o.teacher) != (n.period, n.teacher)]


@rule("TEACHER_FREE", "timetable")
def teacher_free(t: Trial) -> list[Finding]:
    """Another lesson at that period, or a part-timer's day off. Duties aren't modelled."""
    found = []
    for _, new in _once(_teacher_moved(t), lambda x: (x.teacher, x.period)):
        mine = _class(t.after, new.set_code)
        others = sorted(
            {
                x.set_code
                for x in t.after.lessons_at(new.period)
                if x.teacher == new.teacher and x.set_code not in mine
            }
        )
        if others:
            found.append(
                Finding(
                    f"{new.teacher} already teaches {', '.join(others)} at {new.period}.",
                    (new.teacher, new.period, new.set_code, *others),
                )
            )
        if new.period in t.after.teachers[new.teacher].unavailable:
            found.append(
                Finding(
                    f"{new.teacher} isn't available at {new.period}.",
                    (new.teacher, new.period, new.set_code),
                )
            )
    return found


@rule("TEACHER_QUALIFIED", "timetable")
def teacher_qualified(t: Trial) -> list[Finding]:
    found = []
    for old, new in _once(t.moved, lambda x: (x.teacher, x.set_code)):
        course = t.after.sets[new.set_code].course
        if old.teacher == new.teacher or course == "REG":
            continue
        if course not in t.after.teachers[new.teacher].can_teach:
            found.append(
                Finding(
                    f"{new.teacher} isn't listed to teach {t.after.courses[course].name}.",
                    (new.teacher, new.set_code, course),
                )
            )
    return found


@rule("TEACHER_LOAD", "timetable")
def teacher_load(t: Trial) -> list[Finding]:
    limits = t.cfg.rules.thresholds
    teaching = set(t.after.lesson_periods)
    days_by_teacher: dict[str, set[str]] = defaultdict(set)
    for _, new in _teacher_moved(t):
        days_by_teacher[new.teacher].add(_day(new.period))
    found = []
    for code, days in sorted(days_by_teacher.items()):
        teacher = t.after.teachers[code]
        periods = {x.period for x in t.after.lessons if x.teacher == code and x.period in teaching}
        per_day = Counter(_day(p) for p in periods)
        most = teacher.max_per_day or limits.teacher_max_per_day
        for day in sorted(days):
            if per_day[day] > most:
                found.append(
                    Finding(
                        f"{code} would teach {per_day[day]} lessons on {day}; the limit is {most}.",
                        (code, day),
                    )
                )
        cycle = teacher.max_per_cycle or limits.teacher_max_per_cycle
        if len(periods) > cycle:
            found.append(
                Finding(
                    f"{code} would teach {len(periods)} lessons a cycle; the limit is {cycle}.",
                    (code,),
                )
            )
    return found


# ---------------------------------------------------------------- students


@rule("STUDENTS_FREE", "timetable")
def students_free(t: Trial) -> list[Finding]:
    """Students of the set who have another lesson at the new period. Study is free time."""
    found = []
    for old, new in t.moved:
        s = t.after.sets[new.set_code]
        if old.period == new.period or s.course in FREE_TIME:
            continue
        mine = set(t.after.students_of_set(s.code))
        busy: dict[str, set[str]] = defaultdict(set)  # other set -> its students here
        for x in t.after.lessons_at(new.period):
            other = t.after.sets[x.set_code]
            if x.set_code in _class(t.after, s.code) or other.course in FREE_TIME:
                continue
            busy[x.set_code] |= mine & set(t.after.students_of_set(x.set_code))
        busy = {code: ids for code, ids in busy.items() if ids}
        if not busy:
            continue
        students = sorted(set().union(*busy.values()))
        what = ", ".join(
            f"{t.after.courses[t.after.sets[c].course].name} ({c})" for c in sorted(busy)
        )
        n = len(students)
        found.append(
            Finding(
                f"{n} student{'s' if n != 1 else ''} in {s.code} {'have' if n != 1 else 'has'}"
                f" {what} at {new.period}.",
                (*students, s.code, *sorted(busy), new.period),
            )
        )
    return found


# ---------------------------------------------------------------- sets


def _sets_moved(t: Trial) -> dict[str, set[str]]:
    """Each set whose lessons changed period, with the days it moved to."""
    by: dict[str, set[str]] = defaultdict(set)
    for old, new in t.moved:
        if old.period != new.period:
            by[new.set_code].add(_day(new.period))
    return by


@rule("LESSON_COUNT_KEPT", "timetable")
def lesson_count_kept(t: Trial) -> list[Finding]:
    found = []
    for code in sorted(_sets_moved(t)):
        counts = Counter(x.period for x in t.after.lessons if x.set_code == code)
        for period, n in sorted(counts.items()):
            if n > 1:
                total = len(t.before.periods_of_set(code))
                found.append(
                    Finding(
                        f"{code} would have two lessons at {period}, so it would lose one of"
                        f" its {total} lessons.",
                        (code, period),
                    )
                )
    return found


@rule("SAME_DAY_LIMIT", "timetable")
def same_day_limit(t: Trial) -> list[Finding]:
    limit = t.cfg.rules.thresholds.same_day_set_limit
    found = []
    for code, days in sorted(_sets_moved(t).items()):
        per_day = Counter(_day(p) for p in t.after.periods_of_set(code))
        for day in sorted(days):
            if per_day[day] > limit:
                found.append(
                    Finding(
                        f"{code} would meet {per_day[day]} times on {day}; the limit is {limit}.",
                        (code, day),
                    )
                )
    return found


# ---------------------------------------------------------------- swaps


@rule("SWAP_ATOMIC", "timetable")
def swap_atomic(t: Trial) -> list[Finding]:
    """A swap trades two lessons at different periods, both applied as one change. The
    other rules then check the result with both halves moved."""
    found = []
    for e in t.edits:
        if e.kind != "lesson_swap":
            continue
        periods = {before.period for before, _ in e.lessons}
        if len(periods) < 2:
            sets = sorted({before.set_code for before, _ in e.lessons})
            found.append(
                Finding(
                    f"A swap needs two lessons at different periods; both are at {min(periods)}.",
                    (*sets, *sorted(periods)),
                )
            )
    return found
