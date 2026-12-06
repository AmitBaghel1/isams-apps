"""The timetable in memory: an immutable snapshot the rules engine reads.

`lessons` stays the single source of truth for who is where and when; a student's timetable
is always derived from enrolments -> sets -> lessons. `apply` returns a changed copy, so a
trial change never touches the real data.
"""

from collections import defaultdict
from dataclasses import dataclass, field, replace
from functools import cached_property

from app.db import connect

# Decision of 3 Dec 2026: IB study periods are free time, so a student in study can take a
# lesson then. Student clash checks (moves, placement, STUDENTS_FREE) skip these courses.
FREE_TIME = frozenset({"IB-STU"})
# The importer puts lessons that have no room (e.g. PE outdoors) in this placeholder room.
NO_ROOM = "NOROOM"


class UnknownRecord(Exception):
    """A request names a student, set, course or programme that doesn't exist (HTTP 404)."""


@dataclass(frozen=True)
class Course:
    code: str
    name: str
    programme_codes: tuple[str, ...]
    lessons: int
    category: str
    language: str | None
    language_type: str | None  # school | home_language_programme | None
    level: str
    ib_groups: tuple[int, ...]


@dataclass(frozen=True)
class Student:
    id: str
    grade: int
    programme: str
    pathway: str | None
    residency: str
    mtl_status: str
    home_language: str | None
    band: str | None
    tutor_group: str | None
    name: str | None = None  # synthetic school only; the real import keeps IDs, never names


@dataclass(frozen=True)
class SchoolSet:
    code: str
    course: str
    grade: int
    block: str | None
    teacher: str | None
    room: str | None
    capacity: int
    min_size: int


@dataclass(frozen=True)
class Lesson:
    set_code: str
    period: str
    teacher: str
    room: str


@dataclass(frozen=True)
class Room:
    code: str
    block: str
    capacity: int
    type: str


@dataclass(frozen=True)
class Teacher:
    code: str
    can_teach: frozenset[str]  # course codes
    max_per_day: int | None
    max_per_cycle: int | None
    unavailable: frozenset[str]  # period ids (part-timers' days off)


@dataclass(frozen=True)
class Change:
    """Enrolment changes (set moves, placement) and lesson changes (day 10)."""

    add: tuple[tuple[str, str], ...] = ()  # (student_id, set_code)
    remove: tuple[tuple[str, str], ...] = ()
    lessons: tuple[tuple[Lesson, Lesson], ...] = ()  # (before, after), applied in order


@dataclass(frozen=True, eq=False)
class State:
    version: int
    courses: dict[str, Course]
    students: dict[str, Student]
    sets: dict[str, SchoolSet]
    enrolments: frozenset[tuple[str, str]]
    lessons: tuple[Lesson, ...]
    joint: frozenset[frozenset[str]] = field(default_factory=frozenset)
    rooms: dict[str, Room] = field(default_factory=dict)
    teachers: dict[str, Teacher] = field(default_factory=dict)
    lesson_periods: tuple[str, ...] = ()  # the 50 teaching periods (not registration)

    def apply(self, change: Change) -> "State":
        for sid, code in (*change.add, *change.remove):
            if sid not in self.students:
                raise UnknownRecord(f"Unknown student: {sid}")
            if code not in self.sets:
                raise UnknownRecord(f"Unknown set: {code}")
        lessons = list(self.lessons)
        for old, new in change.lessons:
            if old not in lessons:
                raise UnknownRecord(f"{old.set_code} has no lesson at {old.period}")
            lessons[lessons.index(old)] = new
        return replace(
            self,
            enrolments=(self.enrolments - set(change.remove)) | set(change.add),
            lessons=tuple(lessons),
        )

    def lesson(self, code: str, period: str) -> Lesson:
        found = next((x for x in self.lessons_at(period) if x.set_code == code), None)
        if found is None:
            raise UnknownRecord(f"{code} has no lesson at {period}")
        return found

    @cached_property
    def _lessons_by_period(self) -> dict[str, list[Lesson]]:
        by: dict[str, list[Lesson]] = defaultdict(list)
        for lesson in self.lessons:
            by[lesson.period].append(lesson)
        return by

    def lessons_at(self, period: str) -> list[Lesson]:
        return self._lessons_by_period.get(period, [])

    @cached_property
    def _sets_by_student(self) -> dict[str, list[str]]:
        by: dict[str, list[str]] = defaultdict(list)
        for sid, code in self.enrolments:
            by[sid].append(code)
        return {sid: sorted(codes) for sid, codes in by.items()}

    @cached_property
    def _sets_by_course(self) -> dict[str, list[SchoolSet]]:
        by: dict[str, list[SchoolSet]] = defaultdict(list)
        for s in self.sets.values():
            by[s.course].append(s)
        return {c: sorted(v, key=lambda s: s.code) for c, v in by.items()}

    @cached_property
    def _students_by_set(self) -> dict[str, list[str]]:
        by: dict[str, list[str]] = defaultdict(list)
        for sid, code in self.enrolments:
            by[code].append(sid)
        return {code: sorted(ids) for code, ids in by.items()}

    @cached_property
    def _periods_by_set(self) -> dict[str, frozenset[str]]:
        by: dict[str, set[str]] = defaultdict(set)
        for lesson in self.lessons:
            by[lesson.set_code].add(lesson.period)
        return {code: frozenset(p) for code, p in by.items()}

    def sets_of_student(self, sid: str) -> list[str]:
        return self._sets_by_student.get(sid, [])

    def students_of_set(self, code: str) -> list[str]:
        return self._students_by_set.get(code, [])

    def size(self, code: str) -> int:
        return len(self.students_of_set(code))

    @cached_property
    def partner(self) -> dict[str, str]:
        """Joint sets: an IB HL set and the SL set taught with it, each to the other."""
        return {code: next(iter(pair - {code})) for pair in self.joint for code in pair}

    def taught_size(self, code: str) -> int:
        """Students in the room: a joint pair is taught as one class."""
        other = self.partner.get(code)
        return self.size(code) + (self.size(other) if other else 0)

    def periods_of_set(self, code: str) -> frozenset[str]:
        return self._periods_by_set.get(code, frozenset())

    def busy_periods(self, code: str) -> frozenset[str]:
        """The periods a set keeps its students busy: none for study (free time)."""
        if self.sets[code].course in FREE_TIME:
            return frozenset()
        return self.periods_of_set(code)

    def parallel_sets(self, s: SchoolSet) -> list[SchoolSet]:
        """Sets of the same course and grade, this one included."""
        return [p for p in self.sets_of_course(s.course) if p.grade == s.grade]

    def balance_group(self, s: SchoolSet) -> list[SchoolSet]:
        """Parallel sets that meet together (same block): the ones kept balanced. Sets of a
        course in another block serve other students (e.g. 9GEO-4 in the science block)."""
        return [p for p in self.parallel_sets(s) if p.block == s.block]

    def sets_of_course(self, course: str) -> list[SchoolSet]:
        return self._sets_by_course.get(course, [])


def load_state() -> State:
    with connect() as conn:
        conn.execute("set statement_timeout = 10000")
        row = conn.execute("select version from snapshot where id = 1").fetchone()
        version = row[0] if row else 0
        courses = {
            r[0]: Course(r[0], r[1], tuple(r[2]), r[3], r[4], r[5], r[6], r[7], tuple(r[8]))
            for r in conn.execute(
                "select code, name, programme_codes, lessons_per_cycle, category, language,"
                " language_type, level, ib_groups from courses"
            )
        }
        students = {
            r[0]: Student(*r)
            for r in conn.execute(
                "select id, grade, programme_code, pathway, residency, mtl_status,"
                " home_language, band, tutor_group, name from students"
            )
        }
        sets = {
            r[0]: SchoolSet(*r)
            for r in conn.execute(
                "select code, course_code, grade, block_code, teacher_code, default_room_code,"
                " capacity, min_size from sets"
            )
        }
        enrolments = frozenset(
            (r[0], r[1]) for r in conn.execute("select student_id, set_code from enrolments")
        )
        lessons = tuple(
            Lesson(*r)
            for r in conn.execute(
                "select set_code, period_id, teacher_code, room_code from lessons"
            )
        )
        joint = frozenset(frozenset(r) for r in conn.execute("select set_a, set_b from joint_sets"))
        rooms = {
            r[0]: Room(*r) for r in conn.execute("select code, block, capacity, type from rooms")
        }
        teachers = {
            r[0]: Teacher(r[0], frozenset(r[1]), r[2], r[3], frozenset(r[4]))
            for r in conn.execute(
                "select code, can_teach, max_per_day, max_per_cycle, unavailable_periods"
                " from teachers"
            )
        }
        periods = tuple(
            r[0] for r in conn.execute("select id from periods where kind = 'lesson' order by id")
        )
    return State(
        version, courses, students, sets, enrolments, lessons, joint, rooms, teachers, periods
    )


_cache: dict[tuple, State] = {}


def get_state() -> State:
    """The current snapshot, loaded once per snapshot. A reload or demo reset puts the
    version back to 1, so updated_at is part of the key."""
    with connect() as conn:
        row = conn.execute("select version, updated_at from snapshot where id = 1").fetchone()
    key = tuple(row) if row else (0, None)
    if key not in _cache:
        _cache.clear()
        _cache[key] = load_state()
    return _cache[key]
