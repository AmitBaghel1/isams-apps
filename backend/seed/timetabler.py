"""A simple greedy timetabler for the seeded demo school.

Each cohort's 50 periods are cut into blocks. The order the periods are taken in cycles through
the 10 days, so any run of up to 10 periods falls on 10 different days: no set ever meets twice
in one day. Then every set gets a qualified, free teacher and a free room of the right type.
If that fails, the cohort is reshuffled and tried again. The result must be clash-free; it
doesn't have to be a good timetable.
"""

import random
from dataclasses import dataclass, field

DAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri")
DAYS = [(week, day) for week in "AB" for day in DAY_NAMES]


def period_id(week: str, day: str, period: int) -> str:
    return f"{week}-{day.upper()}-P{period}"


PERIODS = [period_id(week, day, p) for week, day in DAYS for p in range(1, 6)]
# D8: one registration (tutor group) period a day, outside the 50 lessons.
REG_PERIODS = [f"{week}-{day.upper()}-TG" for week, day in DAYS]
OVERFLOW_TYPES = ["General", "Science Lab"]


def day_cycle_order(rng: random.Random) -> list[str]:
    """All 50 periods, cycling through the 10 days in a shuffled order.

    Any rotation of this list keeps the property that 10 consecutive periods (wrapping around)
    fall on 10 different days.
    """
    days = DAYS[:]
    rng.shuffle(days)
    return [period_id(week, day, p) for p in range(1, 6) for week, day in days]


@dataclass
class Teacher:
    code: str
    name: str
    department: str
    can_teach: list[str]
    max_per_day: int
    max_per_cycle: int
    unavailable: set[str] = field(default_factory=set)
    is_external_tutor: bool = False
    busy: set[str] = field(default_factory=set)


@dataclass
class Room:
    code: str
    block: str
    capacity: int
    type: str
    busy: set[str] = field(default_factory=set)


class TimetableFailed(Exception):
    """No free teacher or room for a set in this attempt; the cohort is retried."""


def _day(period: str) -> str:
    return period.rsplit("-", 1)[0]


def _teacher_for(sset, teachers: list[Teacher]) -> Teacher | None:
    periods = set(sset.periods)
    best = None
    for t in teachers:
        if sset.course.code not in t.can_teach:
            continue
        if periods & (t.busy | t.unavailable) or len(t.busy) + len(periods) > t.max_per_cycle:
            continue
        days = [_day(p) for p in t.busy | periods]
        if max(days.count(d) for d in set(days)) > t.max_per_day:
            continue
        if best is None or (len(t.busy), t.code) < (len(best.busy), best.code):
            best = t
    return best


def _rooms_for(sset, rooms: list[Room], specialist: dict[str, list[str]]) -> dict | None:
    """A free room of the right type and size for each lesson; a set may move between rooms.

    Non-specialist sets use a general room, or overflow into a science lab (the most spare
    specialist capacity). ROOM_TYPE only covers specialist courses, so that breaks no rule.
    """
    types = specialist.get(sset.course.category, OVERFLOW_TYPES)
    fits = [r for r in rooms if r.type in types and r.capacity >= sset.size]
    # A general room first, then the smallest that fits, so the big rooms stay free; the set
    # keeps its previous room where it can.
    fits.sort(key=lambda r: (r.type != "General", r.capacity, r.code))
    chosen: dict[str, Room] = {}
    for period in sset.periods:
        free = [r for r in fits if period not in r.busy]
        if not free:
            return None
        previous = [r for r in free if r in chosen.values()]
        chosen[period] = (previous or free)[0]
    return chosen


def place(sets: list, teachers: list[Teacher], rooms: list[Room], specialist: dict) -> None:
    """Give every set (whose periods are already chosen) a teacher and rooms, or undo all.

    A set that shares lessons with another (an IB SL set taught with its HL set) takes that
    set's teacher and rooms for its periods, so it's placed after it.
    """
    placed = []
    # Most constrained first: specialist rooms, then the biggest sets; sharing sets last.
    order = sorted(
        sets,
        key=lambda s: (
            s.shares_with is not None,
            s.course.category not in specialist,
            -s.size,
            s.code,
        ),
    )
    try:
        for sset in order:
            if sset.shares_with is not None:
                host = sset.shares_with
                assert host.teacher and set(sset.periods) <= set(host.periods), sset.code
                sset.teacher, sset.rooms = host.teacher, {p: host.rooms[p] for p in sset.periods}
                placed.append(sset)
                continue
            teacher = _teacher_for(sset, teachers)
            by_period = _rooms_for(sset, rooms, specialist)
            if teacher is None or by_period is None:
                missing = "teacher" if teacher is None else "room"
                raise TimetableFailed(f"no free {missing} for {sset.code}")
            teacher.busy |= set(sset.periods)
            for period, room in by_period.items():
                room.busy.add(period)
            sset.teacher, sset.rooms = teacher, by_period
            placed.append(sset)
    except TimetableFailed:
        unplace(placed)
        raise


def unplace(sets: list) -> None:
    for sset in sets:
        if sset.shares_with is None:  # a sharing set's teacher and rooms belong to its host
            if sset.teacher:
                sset.teacher.busy -= set(sset.periods)
            for period, room in sset.rooms.items():
                room.busy.discard(period)
        sset.teacher, sset.rooms = None, {}
