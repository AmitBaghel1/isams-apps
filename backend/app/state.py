"""The timetable in memory: an immutable snapshot the rules engine reads.

`lessons` stays the single source of truth for who is where and when; a student's timetable
is always derived from enrolments -> sets -> lessons. `apply` returns a changed copy, so a
trial change never touches the real data.
"""

from collections import defaultdict
from dataclasses import dataclass, field, replace
from functools import cached_property

from app.db import connect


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
class Change:
    """Day 5 supports enrolment changes; lesson, room and teacher changes come on day 10."""

    add: tuple[tuple[str, str], ...] = ()  # (student_id, set_code)
    remove: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, eq=False)
class State:
    version: int
    courses: dict[str, Course]
    students: dict[str, Student]
    sets: dict[str, SchoolSet]
    enrolments: frozenset[tuple[str, str]]
    lessons: tuple[Lesson, ...]
    joint: frozenset[frozenset[str]] = field(default_factory=frozenset)

    def apply(self, change: Change) -> "State":
        for sid, code in (*change.add, *change.remove):
            if sid not in self.students:
                raise UnknownRecord(f"Unknown student: {sid}")
            if code not in self.sets:
                raise UnknownRecord(f"Unknown set: {code}")
        return replace(self, enrolments=(self.enrolments - set(change.remove)) | set(change.add))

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
    return State(version, courses, students, sets, enrolments, lessons, joint)


_cache: dict[int, State] = {}


def get_state() -> State:
    """The current snapshot, loaded once per snapshot version."""
    with connect() as conn:
        row = conn.execute("select version from snapshot where id = 1").fetchone()
    version = row[0] if row else 0
    if version not in _cache:
        _cache.clear()
        _cache[version] = load_state()
    return _cache[version]
