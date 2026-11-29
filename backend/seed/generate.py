"""Builds the synthetic demo school from config/*.yaml and loads it into Supabase.

Run inside the API container:   uv run python -m seed.generate

* A fixed random seed, so every run produces exactly the same school.
* All people are made up; no real student or staff data is used (AGENTS.md).
* Loading replaces the whole school in one transaction, clears every request, and resets the
  snapshot to version 1.

Timetable structure (decision A, approved 29 Nov 2026; an ASSUMPTION, not school policy):
* Fixed subjects are taught by class (~25 students); each class has its own times for them.
* Choices are taught in blocks shared by the cohort: languages, IGCSE sciences and options,
  and the IB blocks. IB is 3 HL blocks of 8 + 3 SL blocks of 5 + the core block of 11,
  so a student's HL subjects come from the HL blocks.
"""

import csv
import math
import random
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from psycopg import sql

from app.config import Config, load_config
from app.db import connect
from app.settings import settings
from seed.names import FIRST_NAMES, SURNAMES
from seed.timetabler import (
    DAY_NAMES,
    PERIODS,
    Room,
    Teacher,
    TimetableFailed,
    day_cycle_order,
    place,
)

SEED = 2027
OUTPUT_DIR = Path(__file__).parent / "output"
SET_TARGET = 25  # planned students per set
IB_SET_TARGET = 24
IB_FILL = 0.85  # IB sets ~85% full so placement has seats to find
MAX_ATTEMPTS = 1500  # shared-block reshuffles per cohort
MAX_RESTARTS = 30  # whole-timetable restarts when a cohort gets squeezed out
CLASS_TRIES = 500  # subject-order reshuffles for one class before restarting
PART_TIME_MAX_PER_CYCLE = 30  # synthetic: part-timers work 4 days a week
# Each Home Language tutor takes at most this many lessons, so their blocks can still be
# placed without clashing across cohorts. Students beyond it take a school language.
TUTOR_BOOKING_CAP = 16

ABBR = {
    # G7-8, IGCSE, FC
    "English": "ENG", "Mathematics": "MAT", "Science": "SCI", "Physical Education": "PE",
    "Geography": "GEO", "History": "HIS", "Faith, Philosophy & Wellbeing": "FPW", "Art": "ART",
    "Drama": "DRA", "Music": "MUS", "Design & Technology": "DT",
    "English Language + English Literature": "ENG", "Biology": "BIO", "Chemistry": "CHE",
    "Physics": "PHY", "Coordinated Sciences (double award)": "COS", "Economics": "ECO",
    "Religious Studies": "RS", "Computer Science": "CS", "Design Technology": "DT",
    "PE Core": "PEC", "Science (Physics, Chemistry, Biology)": "SCI",
    "English (Literature and Language)": "ENG", "Humanities: Global Perspectives": "GP",
    "Humanities: History": "HIS", "Wellbeing / Religious Education": "WRE",
    "Theory of Knowledge": "TOK", "Study periods": "STU",
    # Languages
    "Chinese": "CHI", "Malay": "MAL", "Tamil": "TAM", "Hindi": "HIN", "Indonesian": "IND",
    "Spanish": "SPA", "Home Language": "HOME",
    # IB
    "English Literature": "ENGLIT", "Indonesian Literature": "INDLIT",
    "English Language & Literature": "ENGLL", "Chinese Language & Literature": "CHILL",
    "Japanese Language & Literature": "JPNLL", "Home Language Language & Literature": "HOMELL",
    "Chinese Mandarin B": "CHIB", "English B": "ENGB", "Spanish B": "SPAB",
    "Home Language B": "HOMEB", "Hindi B": "HINB", "Indonesian B": "INDB", "Malay B": "MALB",
    "Tamil B": "TAMB", "French ab initio": "FREAI", "Indonesian ab initio": "INDAI",
    "Mandarin ab initio": "MANAI", "Spanish ab initio": "SPAAI",
    "Business & Management": "BM", "Psychology": "PSY",
    "Environmental Systems & Societies": "ESS", "Sports Exercise & Health Science": "SEHS",
    "Mathematics Analysis & Approaches": "MAA",
    "Mathematics Applications & Interpretation": "MAI", "Theatre": "THE", "Visual Art": "VA",
}  # fmt: skip

DEPARTMENT = {
    "ENG": "English", "ENGLIT": "English", "ENGLL": "English", "ENGB": "English",
    "MAT": "Mathematics", "MAA": "Mathematics", "MAI": "Mathematics",
    "SCI": "Science", "BIO": "Science", "CHE": "Science", "PHY": "Science", "COS": "Science",
    "SEHS": "Science",
    "GEO": "Humanities", "HIS": "Humanities", "ECO": "Humanities", "RS": "Humanities",
    "GP": "Humanities", "BM": "Humanities", "PSY": "Humanities", "ESS": "Humanities",
    "FPW": "Wellbeing", "WRE": "Wellbeing", "TOK": "Wellbeing", "STU": "Wellbeing",
    "PE": "Physical Education", "PEC": "Physical Education",
    "ART": "Art", "VA": "Art", "MUS": "Music", "DRA": "Drama", "THE": "Drama",
    "DT": "Design & Technology", "CS": "Computer Science",
    "CHI": "Chinese", "CHILL": "Chinese", "CHIB": "Chinese", "MANAI": "Chinese",
    "MAL": "Malay", "MALB": "Malay", "TAM": "Tamil", "TAMB": "Tamil", "HIN": "Hindi",
    "HINB": "Hindi", "IND": "Indonesian", "INDLIT": "Indonesian", "INDB": "Indonesian",
    "INDAI": "Indonesian", "SPA": "Spanish", "SPAB": "Spanish", "SPAAI": "Spanish",
    "FREAI": "French", "JPNLL": "Japanese",
    "HOME": "Home Languages", "HOMELL": "Home Languages", "HOMEB": "Home Languages",
}  # fmt: skip

# Room-type categories; must match the keys of thresholds.specialist_rooms in rules.yaml.
CATEGORY = {
    "SCI": "Science", "BIO": "Science", "CHE": "Science", "PHY": "Science", "COS": "Science",
    "SEHS": "Science", "DT": "Design & Technology", "ART": "Art", "VA": "Art", "MUS": "Music",
    "DRA": "Drama", "THE": "Drama", "CS": "Computer Science", "PE": "Physical Education",
    "PEC": "Physical Education",
}  # fmt: skip

LANGUAGE_OF = {"CHI": "Chinese", "MAL": "Malay", "TAM": "Tamil", "HIN": "Hindi",
               "IND": "Indonesian", "SPA": "Spanish"}  # fmt: skip

HOME_CODE = {"Korean": "KOR", "Japanese": "JPN", "Vietnamese": "VIE", "Thai": "THA",
             "French": "FRE", "German": "GER", "Tagalog": "TGL"}  # fmt: skip

TUTORS = [("HT01", ["Korean"]), ("HT02", ["Japanese"]), ("HT03", ["Vietnamese"]),
          ("HT04", ["Thai"]), ("HT05", ["French", "German"]), ("HT06", ["Tagalog"])]  # fmt: skip

# IGCSE option block menus: O1 holds the Humanities (1st option); Pathway B's 3rd option
# sits in S3 while Pathway A has Physics there.
O2_MENU = ["Art", "Drama", "Music", "Physical Education", "Computer Science", "Design Technology"]
S3_MENU = ["Economics", "Geography", "History", "Computer Science"]

PART_TIME_DEPARTMENTS = ["Physical Education", "Mathematics", "English", "Science",
                         "Humanities", "Chinese"]  # fmt: skip


# ---------------------------------------------------------------- records


@dataclass
class Course:
    code: str
    name: str
    programme_codes: list[str]
    lessons: int
    subject: str  # e.g. "ECO"; department and room category come from this
    set_part: str  # e.g. "ECOHL" in set code 11ECOHL-1
    level: str = "none"
    ib_groups: list[int] = field(default_factory=list)
    examined: bool = True
    language: str | None = None

    @property
    def category(self) -> str:
        return CATEGORY.get(self.subject, DEPARTMENT[self.subject])

    @property
    def language_type(self) -> str | None:
        if self.subject.startswith("HOME"):
            return "home_language_programme"
        return "school" if self.language else None


@dataclass
class Student:
    id: str
    name: str
    grade: int
    programme: str
    pathway: str | None
    residency: str
    mtl_status: str
    home_language: str | None
    cohort: str
    class_no: int = 0
    tutor_group: str = ""
    picks: dict[str, tuple[str, str | None]] = field(default_factory=dict)  # column -> course


@dataclass
class SchoolSet:
    code: str
    course: Course
    grade: int
    cohort: str
    column: str | None  # shared block column, or None for a class set
    class_no: int | None
    home_language: str | None  # Home Language tutor sets only
    students: list[str] = field(default_factory=list)
    periods: list[str] = field(default_factory=list)
    teacher: Teacher | None = None
    rooms: dict[str, Room] = field(default_factory=dict)  # period -> room for that lesson

    @property
    def room(self) -> Room:
        """The default room: the one most of its lessons use."""
        counts = Counter(r.code for r in self.rooms.values())
        code = max(counts, key=lambda c: (counts[c], c))
        return next(r for r in self.rooms.values() if r.code == code)

    @property
    def capacity(self) -> int:
        """Bounded by the smallest room it uses. IB sets ~85% full to leave seats."""
        room_cap = min(r.capacity for r in self.rooms.values())
        if self.course.level in ("HL", "SL", "ab_initio"):
            return min(room_cap, math.ceil(len(self.students) / IB_FILL))
        return room_cap

    @property
    def min_size(self) -> int:
        return 1 if self.home_language else min(8, self.capacity)  # ASSUMPTION threshold


@dataclass
class Cohort:
    code: str
    grade: int
    kind: str  # G78 | IGCSE | FC | IBDP
    size: int
    classes: int
    shared: list[tuple[str, int]]  # block columns in carve order
    class_courses: list[str]  # course codes taught by class
    composite: dict[str, list[str]] = field(default_factory=dict)  # SC = S1 + S2


@dataclass
class School:
    config: Config
    courses: dict[str, Course]
    cohorts: list[Cohort]
    students: list[Student]
    sets: list[SchoolSet]
    teachers: list[Teacher]
    rooms: list[Room]
    blocks: dict[str, tuple[int, list[str]]]  # code -> (grade, periods)
    demo_links: dict[str, str]  # demo username -> teacher code


# ---------------------------------------------------------------- courses


def build_courses(cfg: Config) -> dict[str, Course]:
    courses: dict[str, Course] = {}
    prog = cfg.curriculum.programmes

    def add(prefix, name, programmes, lessons, *, set_prefix="", level="none", groups=(),
            examined=True, language=None) -> None:  # fmt: skip
        subject = ABBR[name]
        suffix = {"HL": "HL", "SL": "SL", "ab_initio": "SL"}.get(level, "")
        code = f"{prefix}-{subject}" + (f"-{suffix}" if suffix else "")
        courses[code] = Course(code, name, list(programmes), lessons, subject,
                               f"{set_prefix}{subject}{suffix}", level, list(groups), examined,
                               language or LANGUAGE_OF.get(subject))  # fmt: skip

    for comp in prog["G78"].components:
        for name in comp.options or [comp.name]:
            add("G78", name, ["G78"], comp.lessons, examined=comp.examined)

    for code in ("IGCSE_A", "IGCSE_B"):
        for comp in prog[code].components:
            for name in comp.options or [comp.name]:
                full = f"IG-{ABBR[name]}"
                if full in courses:
                    courses[full].programme_codes.append(code)
                else:
                    add("IG", name, [code], comp.lessons, examined=comp.examined)

    for comp in prog["FC"].components:
        for name in comp.options or [comp.name]:
            add("FC", name, ["FC"], comp.lessons, set_prefix="FC", examined=comp.examined)

    ib = prog["IBDP"].ib
    assert ib
    for c in cfg.ib.courses:
        for level in c.levels:
            lvl = "ab_initio" if c.ab_initio else level
            lessons = ib.hl_lessons if level == "HL" else ib.sl_lessons
            add("IB", c.name, ["IBDP"], lessons, level=lvl, groups=c.groups,
                language=c.language)  # fmt: skip
    for comp in prog["IBDP"].components:
        add("IB", comp.name, ["IBDP"], comp.lessons, examined=comp.examined)
    return courses


def ib_code(name: str, level: str) -> str:
    return f"IB-{ABBR[name]}-{level}"


# ---------------------------------------------------------------- cohorts


def build_cohorts(cfg: Config) -> list[Cohort]:
    prog = cfg.curriculum.programmes

    def lessons(programme: str, name: str) -> int:
        return next(c.lessons for c in prog[programme].components if c.name == name)

    def fixed(programme: str, prefix: str, skip: frozenset[str] = frozenset()) -> list[str]:
        return [f"{prefix}-{ABBR[c.name]}" for c in prog[programme].components
                if not c.options and c.name not in skip]  # fmt: skip

    g78 = [("LANG", lessons("G78", "Language"))]
    sciences = frozenset({"Biology", "Chemistry", "Physics"})
    igcse = [("LANG", lessons("IGCSE_A", "Additional Language")),
             ("S1", 5), ("S2", 5), ("S3", 5), ("O1", 5), ("O2", 5)]  # fmt: skip
    fc = [("LANG", lessons("FC", "Additional Language")), ("ARTS", lessons("FC", "The Arts"))]
    ib = prog["IBDP"].ib
    assert ib
    # Study periods are one supervised study hall per grade (the library), not by class.
    study = lessons("IBDP", "Study periods")
    ibdp = (
        [(f"HL{n}", ib.hl_lessons) for n in (1, 2, 3)]
        + [(f"SL{n}", ib.sl_lessons) for n in (1, 2, 3)]
        + [("STU", study)]
    )
    sc = {"SC": ["S1", "S2"]}
    return [
        Cohort("G7", 7, "G78", 100, 4, g78, fixed("G78", "G78")),
        Cohort("G8", 8, "G78", 100, 4, g78, fixed("G78", "G78")),
        Cohort("G9", 9, "IGCSE", 100, 4, igcse, fixed("IGCSE_A", "IG", sciences), sc),
        Cohort("G10I", 10, "IGCSE", 60, 3, igcse, fixed("IGCSE_A", "IG", sciences), sc),
        Cohort("G10F", 10, "FC", 40, 2, fc, fixed("FC", "FC")),
        Cohort("G11", 11, "IBDP", 100, 4, ibdp, fixed("IBDP", "IB", frozenset({"Study periods"}))),
        Cohort("G12", 12, "IBDP", 100, 4, ibdp, fixed("IBDP", "IB", frozenset({"Study periods"}))),
    ]


# ---------------------------------------------------------------- students


class TutorBook:
    """Caps each Home Language tutor's load so their blocks can still fit in the cycle."""

    def __init__(self, max_per_cycle: int):
        self.max = max_per_cycle
        self.load: dict[str, int] = defaultdict(int)
        self.booked: dict[tuple[str, str, str], str] = {}  # (tutor, cohort, column) -> language

    def reserve(self, language: str, cohort: str, column: str, lessons: int) -> bool:
        tutor = next(code for code, langs in TUTORS if language in langs)
        key = (tutor, cohort, column)
        if key in self.booked:
            # A tutor teaches one language per block (HT05 covers French and German).
            return self.booked[key] == language
        if any(t == tutor and c == cohort for t, c, _ in self.booked):
            return False  # one block per tutor per cohort keeps their blocks placeable
        if self.load[tutor] + lessons > self.max:
            return False
        self.load[tutor] += lessons
        self.booked[key] = language
        return True


def language_profile(rng: random.Random, cfg: Config) -> tuple[str, str, str]:
    """Residency, MTL status and home language. ~45% SC, ~15% PR, ~40% International."""
    r = rng.random()
    residency = "SC" if r < 0.45 else "PR" if r < 0.60 else "International"
    if residency != "International":
        if rng.random() < 0.08:  # MTL-in-lieu (Hindi is the assumed in-lieu language)
            return residency, "MTL-in-lieu", rng.choice(cfg.languages.mtl_in_lieu)
        return residency, "MTL", rng.choices(cfg.languages.mtl, weights=[60, 25, 15])[0]
    if rng.random() < 0.375:  # ~15% of all students: a home language not on the school list
        return residency, "Not applicable", rng.choice(cfg.languages.home_languages)
    return residency, "Not applicable", rng.choice(["English", "Indonesian", "Spanish"])


def school_language(s: Student, rng, cfg, tutors: TutorBook, lang_lessons: int):
    """The language slot (G7-8, IGCSE, FC): (language name, home language or None)."""
    if s.mtl_status in ("MTL", "MTL-in-lieu"):
        return s.home_language, None
    hl = s.home_language
    if (hl and hl in cfg.languages.home_languages and rng.random() < 0.6
            and tutors.reserve(hl, s.cohort, "LANG", lang_lessons)):  # fmt: skip
        return "Home Language", hl
    if hl in cfg.languages.school_languages:
        return hl, None
    return rng.choice(["Spanish", "Indonesian", "Chinese"]), None


def ib_picks(s: Student, rng: random.Random, cfg: Config, tutors: TutorBook) -> None:
    hl, mtl = s.home_language, s.mtl_status
    home = hl in cfg.languages.home_languages
    g1_home = home and rng.random() < 0.5 and tutors.reserve(hl, s.cohort, "HL1", 8)
    if g1_home:
        g1 = "Home Language Language & Literature"
    elif mtl == "MTL" and hl == "Chinese" and rng.random() < 0.4:
        g1 = "Chinese Language & Literature"
    elif hl == "Indonesian" and rng.random() < 0.5:
        g1 = "Indonesian Literature"
    else:
        g1 = rng.choice(["English Literature", "English Language & Literature"])
    g1_language = hl if g1_home else next(c.language for c in cfg.ib.courses if c.name == g1)
    s.picks["HL1"] = (ib_code(g1, "HL"), hl if g1_home else None)

    mtl_b = {"Chinese": "Chinese Mandarin B", "Malay": "Malay B", "Tamil": "Tamil B"}
    g2_home = None
    if mtl == "MTL" and g1 != "Chinese Language & Literature":
        assert hl, "MTL students always have a home language"
        g2 = mtl_b[hl]
    elif mtl == "MTL-in-lieu":
        g2 = "Hindi B"
    elif home and not g1_home and tutors.reserve(hl, s.cohort, "SL1", 5):
        g2, g2_home = "Home Language B", hl
    else:
        choices = [c for c in cfg.ib.courses
                   if c.name in ("Spanish B", "French ab initio", "Spanish ab initio")
                   and c.language not in (hl, g1_language)]  # fmt: skip
        g2 = rng.choice(choices).name
    s.picks["SL1"] = (ib_code(g2, "SL"), g2_home)

    g3 = rng.choice(["Economics", "History", "Geography", "Business & Management", "Psychology",
                     "Environmental Systems & Societies"])  # fmt: skip
    g4 = rng.choice(["Biology", "Chemistry", "Physics", "Sports Exercise & Health Science",
                     "Computer Science", "Design Technology"])  # fmt: skip
    s.picks["HL2"] = (ib_code(g3, "HL"), None)
    s.picks["HL3"] = (ib_code(g4, "HL"), None)
    maths = ["Mathematics Analysis & Approaches", "Mathematics Applications & Interpretation"]
    g5 = rng.choices(maths, weights=[55, 45])[0]
    s.picks["SL2"] = (ib_code(g5, "SL"), None)
    if rng.random() < 0.8:
        sixth = rng.choice(["Music", "Theatre", "Visual Art"])
    else:  # a second subject from Groups 3-4 in place of an Art
        sixth = rng.choice([x for x in ("Economics", "Psychology", "Geography", "History",
                                        "Biology", "Chemistry", "Physics", "Computer Science")
                            if x not in (g3, g4)])  # fmt: skip
    s.picks["SL3"] = (ib_code(sixth, "SL"), None)


def build_students(cfg: Config, cohorts: list[Cohort], rng: random.Random) -> list[Student]:
    tutors = TutorBook(TUTOR_BOOKING_CAP)
    igcse = cfg.curriculum.programmes["IGCSE_A"]
    assert igcse.option_rules
    rules = igcse.option_rules
    fc_arts = next(c.options for c in cfg.curriculum.programmes["FC"].components
                   if c.name == "The Arts")  # fmt: skip
    assert fc_arts
    students: list[Student] = []
    # IB books Home Language tutors first, so tutors keep room for IB (scenario 7).
    for cohort in sorted(cohorts, key=lambda c: c.kind != "IBDP"):
        lang_lessons = dict(cohort.shared).get("LANG", 0)
        for i in range(cohort.size):
            residency, mtl, home = language_profile(rng, cfg)
            name = f"{rng.choice(FIRST_NAMES)} {rng.choice(SURNAMES)}"
            pathway = None
            programme = {"G78": "G78", "FC": "FC", "IBDP": "IBDP"}.get(cohort.kind, "")
            if cohort.kind == "IGCSE":
                pathway = "A" if i < round(0.6 * cohort.size) else "B"
                programme = f"IGCSE_{pathway}"
            s = Student("", name, cohort.grade, programme, pathway,
                        residency, mtl, home, cohort.code)  # fmt: skip
            if cohort.kind == "IBDP":
                ib_picks(s, rng, cfg, tutors)
                s.picks["STU"] = ("IB-STU", None)
            else:
                lang, tutor_lang = school_language(s, rng, cfg, tutors, lang_lessons)
                prefix = {"G78": "G78", "IGCSE": "IG", "FC": "FC"}[cohort.kind]
                s.picks["LANG"] = (f"{prefix}-{ABBR[lang]}", tutor_lang)
            if cohort.kind == "IGCSE":
                # Option block menus (part of assumption A). Every pick is still allowed by
                # the option rules: 1st a Humanity, the rest from later_from, no duplicates.
                first = rng.choice(rules.first_from)
                second = rng.choice([o for o in O2_MENU if o in rules.later_from])
                s.picks["O1"] = (f"IG-{ABBR[first]}", None)
                s.picks["O2"] = (f"IG-{ABBR[second]}", None)
                if pathway == "A":
                    s.picks |= {"S1": ("IG-BIO", None), "S2": ("IG-CHE", None),
                                "S3": ("IG-PHY", None)}  # fmt: skip
                else:
                    third = rng.choice([o for o in S3_MENU if o not in (first, second)])
                    s.picks |= {"SC": ("IG-COS", None), "S3": (f"IG-{ABBR[third]}", None)}
            if cohort.kind == "FC":
                s.picks["ARTS"] = (f"FC-{ABBR[rng.choice(fc_arts)]}", None)
            students.append(s)
    students.sort(key=lambda s: (s.grade, s.cohort))  # stable: IDs follow grade order
    for n, s in enumerate(students, 1):
        s.id = f"S{n:04d}"
    return students


# ---------------------------------------------------------------- sets


def build_sets(courses: dict[str, Course], cohorts: list[Cohort], students: list[Student],
               rng: random.Random) -> list[SchoolSet]:  # fmt: skip
    sets: list[SchoolSet] = []
    numbers: dict[tuple[int, str], int] = defaultdict(int)

    def new_set(cohort: Cohort, course: Course, column, class_no, home) -> SchoolSet:
        part = course.set_part + (HOME_CODE[home] if home else "")
        numbers[(cohort.grade, part)] += 1
        sset = SchoolSet(f"{cohort.grade}{part}-{numbers[(cohort.grade, part)]}", course,
                         cohort.grade, cohort.code, column, class_no, home)  # fmt: skip
        sets.append(sset)
        return sset

    for cohort in cohorts:
        members = [s for s in students if s.cohort == cohort.code]
        rng.shuffle(members)
        for i, s in enumerate(members):
            s.class_no = i % cohort.classes + 1
            s.tutor_group = f"{cohort.code[1:]}-{s.class_no}"
        for class_no in range(1, cohort.classes + 1):
            in_class = sorted(s.id for s in members if s.class_no == class_no)
            for code in cohort.class_courses:
                new_set(cohort, courses[code], None, class_no, None).students = in_class

        demand: dict[tuple[str, str, str | None], list[str]] = defaultdict(list)
        for s in sorted(members, key=lambda s: s.id):
            for column, (code, home) in s.picks.items():
                demand[(column, code, home)].append(s.id)
        target = IB_SET_TARGET if cohort.kind == "IBDP" else SET_TARGET
        for (column, code, home), ids in sorted(demand.items(), key=lambda kv: str(kv[0])):
            n = 1 if home or code == "IB-STU" else math.ceil(len(ids) / target)
            for k in range(n):
                new_set(cohort, courses[code], column, None, home).students = ids[k::n]
    return sets


# ---------------------------------------------------------------- staff and rooms


def build_rooms() -> list[Room]:
    rooms = [Room(f"LAB{n:02d}", "CLC", 26, "Science Lab") for n in range(1, 13)]
    specialist = [("ART", "Wisdom", "Art", 2), ("DT", "Wisdom", "D&T", 2),
                  ("MUS", "Wisdom", "Music", 2), ("ICT", "Solomon", "ICT", 2),
                  ("GYM", "Sports", "Gym", 3)]  # fmt: skip
    for prefix, block, kind, count in specialist:
        rooms += [Room(f"{prefix}{n}", block, 26 if kind != "Gym" else 30, kind)
                  for n in range(1, count + 1)]  # fmt: skip
    rooms += [Room("BLACKBOX", "Wisdom", 28, "Drama"), Room("STUDIO", "Wisdom", 26, "Drama"),
              Room("POOL", "Sports", 30, "Pool")]  # fmt: skip
    rooms.append(Room("LIBRARY", "CLC", 100, "General"))  # IB study halls
    general_caps = [28] * 12 + [26] * 11
    for n, cap in enumerate(general_caps):
        block = "Solomon" if n % 2 == 0 else "Wisdom"
        rooms.append(Room(f"{block[0]}{101 + n}", block, cap, "General"))
    assert len(rooms) == 50
    return rooms


def build_teachers(cfg: Config, sets: list[SchoolSet], rng: random.Random) -> list[Teacher]:
    t = cfg.rules.thresholds
    load: dict[str, int] = defaultdict(int)
    courses_of: dict[str, set[str]] = defaultdict(set)
    concurrent: dict[tuple[str, str, str], int] = defaultdict(int)
    for s in sets:
        if s.home_language:
            continue
        dept = DEPARTMENT[s.course.subject]
        load[dept] += s.course.lessons
        courses_of[dept].add(s.course.code)
        if s.column:
            concurrent[(dept, s.cohort, s.column)] += 1
    teachers: list[Teacher] = []
    for dept in sorted(load):
        peak = max((n for (d, _, _), n in concurrent.items() if d == dept), default=1)
        count = max(math.ceil(load[dept] / 26) + 1, peak)
        for k in range(count):
            part_time = dept in PART_TIME_DEPARTMENTS and k == count - 1
            day = rng.choice(DAY_NAMES)
            teachers.append(Teacher(
                code=f"T{len(teachers) + 1:03d}",
                name=f"{rng.choice(FIRST_NAMES)} {rng.choice(SURNAMES)}",
                department=dept,
                can_teach=sorted(courses_of[dept]),
                max_per_day=t.teacher_max_per_day,
                max_per_cycle=PART_TIME_MAX_PER_CYCLE if part_time else t.teacher_max_per_cycle,
                unavailable={p for p in PERIODS if f"-{day.upper()}-" in p} if part_time else set(),
            ))  # fmt: skip
    home_courses = sorted({s.course.code for s in sets if s.home_language})
    for code, languages in TUTORS:
        teachers.append(Teacher(code, f"{rng.choice(FIRST_NAMES)} {rng.choice(SURNAMES)}",
                                "Home Languages", home_courses, t.teacher_max_per_day,
                                t.teacher_max_per_cycle, is_external_tutor=True,
                                languages=languages))  # fmt: skip
    return teachers


# ---------------------------------------------------------------- timetable


def timetable(cfg: Config, cohorts, sets, teachers, rooms, rng):
    """Two phases. Shared blocks are the rigid part: every set in a block meets at the same
    time, so all cohorts' blocks are placed first. Class subjects are flexible, so they're
    fitted around them afterwards, reshuffling one class at a time."""
    specialist = cfg.rules.thresholds.specialist_rooms
    blocks: dict[str, tuple[int, list[str]]] = {}
    remainders: dict[str, list[str]] = {}
    tutor_of = {lang: t for t in teachers for lang in t.languages}
    # Most constrained first: IB blocks need several Home Language tutors free at once, then
    # IGCSE packs specialist option sets into a few columns.
    rank = {"IBDP": 0, "IGCSE": 1, "G78": 2, "FC": 3}
    tutor_sets: dict[str, int] = defaultdict(int)
    for s in sets:
        tutor_sets[s.cohort] += bool(s.home_language)
    ordered = sorted(cohorts, key=lambda c: (rank[c.kind], -tutor_sets[c.code], c.code))
    # Rooms each period will need: booked by placed blocks + class sets still to come.
    load: dict[str, int] = defaultdict(int)

    for cohort in ordered:  # phase 1: shared blocks
        shared = [s for s in sets if s.cohort == cohort.code and s.column]
        tutored = {s.column for s in shared if s.home_language}
        last: Exception | None = None
        for _ in range(MAX_ATTEMPTS):
            base = day_cycle_order(rng)
            # Shuffle the column order (S1 and S2 stay adjacent: SC spans both), tutored first.
            units = [[c] for c in cohort.shared if c[0] not in ("S1", "S2")]
            if any(c[0] == "S1" for c in cohort.shared):
                units.append([c for c in cohort.shared if c[0] in ("S1", "S2")])
            rng.shuffle(units)
            units.sort(key=lambda unit: unit[0][0] not in tutored)
            best = None
            for shift in range(len(base)):
                order = base[shift:] + base[:shift]
                columns, pos = {}, 0
                for column, n in (c for unit in units for c in unit):
                    columns[column] = order[pos : pos + n]
                    pos += n
                # Every tutor the blocks need must be free.
                if any(set(columns[s.column or ""]) & tutor_of[s.home_language].busy
                       for s in shared if s.home_language):  # fmt: skip
                    continue
                # Then keep the busiest period as quiet as possible: spreads room demand.
                extra: dict[str, int] = defaultdict(int)
                for s in shared:
                    for p in columns[s.column or ""] if s.column in columns else []:
                        extra[p] += 1
                for p in order[pos:]:
                    extra[p] += cohort.classes
                score = (max(load[p] + extra[p] for p in PERIODS), rng.random())
                if best is None or score < best[0]:
                    best = (score, order, columns, pos)
            if best is None:
                continue
            _, order, columns, pos = best
            for name, parts in cohort.composite.items():
                columns[name] = [p for part in parts for p in columns[part]]
            for s in shared:
                s.periods = columns[s.column or ""]
                assert len(s.periods) == s.course.lessons, s.code
            try:
                place(shared, teachers, rooms, specialist)
                break
            except TimetableFailed as failure:
                last = failure
        else:
            raise RuntimeError(f"{cohort.code}: no block timetable after {MAX_ATTEMPTS}: {last}")
        remainders[cohort.code] = order[pos:]
        for s in shared:
            for p in s.periods:
                load[p] += 1
        for p in order[pos:]:
            load[p] += cohort.classes
        for column, periods in columns.items():
            if any(s.column == column for s in shared):
                blocks[f"{cohort.code}-{column}"] = (cohort.grade, periods)

    for cohort in ordered:  # phase 2: class subjects, one class at a time
        remainder = remainders[cohort.code]
        for class_no in range(1, cohort.classes + 1):
            class_sets = [s for s in sets if s.cohort == cohort.code and s.class_no == class_no]
            for _ in range(CLASS_TRIES):
                rng.shuffle(class_sets)
                at = 0
                for s in class_sets:
                    s.periods = remainder[at : at + s.course.lessons]
                    at += s.course.lessons
                assert at == len(remainder), f"{cohort.code}: class subjects don't fill 50"
                try:
                    place(class_sets, teachers, rooms, specialist)
                    break
                except TimetableFailed as failure:
                    last = failure
            else:
                raise RuntimeError(f"{cohort.code} class {class_no}: no timetable: {last}")
    return blocks


def build_school(seed: int = SEED) -> School:
    cfg = load_config(settings.config_dir)
    assert set(cfg.languages.home_languages) <= {lang for _, ls in TUTORS for lang in ls}
    rng = random.Random(seed)
    courses = build_courses(cfg)
    cohorts = build_cohorts(cfg)
    students = build_students(cfg, cohorts, rng)
    sets = build_sets(courses, cohorts, students, rng)
    teachers = build_teachers(cfg, sets, rng)
    rooms = build_rooms()
    for restart in range(MAX_RESTARTS):
        try:
            blocks = timetable(cfg, cohorts, sets, teachers, rooms, rng)
            break
        except RuntimeError:
            if restart == MAX_RESTARTS - 1:
                raise
            for resource in (*teachers, *rooms):
                resource.busy.clear()
            for sset in sets:
                sset.teacher, sset.rooms = None, {}

    by_code = {s.code: s for s in sets}
    part_time_pe = next(t for t in teachers
                        if t.department == "Physical Education" and t.unavailable)  # fmt: skip
    links = {}
    for username, set_code in [("teacher01", "9CHE-1"), ("teacher02", "11ECOHL-1"),
                               ("teacher03", "9MAT-1"), ("teacher04", "9ENG-1")]:  # fmt: skip
        teacher = by_code[set_code].teacher
        assert teacher
        links[username] = teacher.code
    links["teacher05"] = part_time_pe.code
    assert len(set(links.values())) == 5, "demo teachers must be five different people"
    return School(cfg, courses, cohorts, students, sets, teachers, rooms, blocks, links)


# ---------------------------------------------------------------- output


def tables(school: School) -> dict[str, tuple[list[str], list[tuple]]]:
    """Every table to load, as (columns, rows), in insert order (parents first)."""
    cfg = school.config
    langs = cfg.languages
    all_languages = list(dict.fromkeys(langs.school_languages + langs.home_languages + ["English"]))
    slots = []
    for code, programme in cfg.curriculum.programmes.items():
        slots += [(code, c.name, c.options, True) for c in programme.components if c.options]
    slots += [("IBDP", f"Group {g}", [name], True) for g, name in cfg.ib.groups.items()]
    return {
        "programmes": (["code", "name", "grades", "total_lessons"],
                       [(code, p.name, p.grades, p.total_lessons)
                        for code, p in cfg.curriculum.programmes.items()]),
        "courses": (["code", "name", "programme_codes", "level", "ib_groups",
                     "lessons_per_cycle", "category", "language_type", "examined"],
                    [(c.code, c.name, c.programme_codes, c.level, c.ib_groups, c.lessons,
                      c.category, c.language_type, c.examined)
                     for c in school.courses.values()]),
        "languages": (["name", "is_mtl_approved", "offered_in_school", "home_language_only"],
                      [(name, name in langs.mtl,
                        name in langs.school_languages or name == "English",
                        name in langs.home_languages and name not in langs.school_languages)
                       for name in all_languages]),
        "selection_slots": (["programme_code", "slot", "allowed_categories", "required"], slots),
        "periods": (["id", "week", "day", "period"],
                    [(p, p[0], next(d for d in DAY_NAMES if d.upper() in p), int(p[-1]))
                     for p in PERIODS]),
        "rooms": (["code", "block", "capacity", "type"],
                  [(r.code, r.block, r.capacity, r.type) for r in school.rooms]),
        "teachers": (["code", "name", "department", "can_teach", "max_per_day",
                      "max_per_cycle", "unavailable_periods", "is_external_tutor"],
                     [(t.code, t.name, t.department, t.can_teach, t.max_per_day,
                       t.max_per_cycle, sorted(t.unavailable), t.is_external_tutor)
                      for t in school.teachers]),
        "blocks": (["code", "grade", "periods"],
                   [(code, grade, periods) for code, (grade, periods) in school.blocks.items()]),
        "sets": (["code", "course_code", "grade", "block_code", "teacher_code",
                  "default_room_code", "capacity", "min_size"],
                 [(s.code, s.course.code, s.grade,
                   f"{s.cohort}-{s.column}" if s.column else None,
                   s.teacher.code if s.teacher else None, s.room.code,
                   s.capacity, s.min_size) for s in school.sets]),
        "lessons": (["set_code", "period_id", "teacher_code", "room_code"],
                    [(s.code, p, s.teacher.code, s.rooms[p].code)
                     for s in school.sets if s.teacher for p in s.periods]),
        "students": (["id", "name", "grade", "programme_code", "pathway", "residency",
                      "mtl_status", "home_language", "tutor_group"],
                     [(s.id, s.name, s.grade, s.programme, s.pathway, s.residency,
                       s.mtl_status, s.home_language, s.tutor_group) for s in school.students]),
        "enrolments": (["student_id", "set_code", "fee_applies", "source"],
                       [(sid, s.code, bool(s.home_language) and
                         cfg.languages.home_language_programme.fee_applies, "seed")
                        for s in school.sets for sid in s.students]),
    }  # fmt: skip


def _cell(value) -> str:
    if isinstance(value, list):
        return "{" + ",".join(str(v) for v in value) + "}"
    return "" if value is None else str(value)


def write_csv(school: School, directory: Path = OUTPUT_DIR) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for name, (columns, rows) in tables(school).items():
        with (directory / f"{name}.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(columns)
            writer.writerows([_cell(v) for v in row] for row in rows)


CLEAR_ORDER = ["change_list", "audit_log", "change_requests", "student_selections",
               "enrolments", "lessons", "sets", "blocks", "students", "teachers", "rooms",
               "periods", "selection_slots", "courses", "languages", "programmes"]  # fmt: skip


def load(school: School) -> None:
    """Replace the whole demo school in one transaction; on any error nothing changes."""
    names = {t.code: t for t in school.teachers}
    with connect() as conn:
        conn.execute("set local statement_timeout = 0")
        for table in CLEAR_ORDER:
            conn.execute(sql.SQL("delete from {}").format(sql.Identifier(table)))
        conn.execute("alter sequence change_request_seq restart")
        with conn.cursor() as cur:
            for table, (columns, rows) in tables(school).items():
                insert = sql.SQL("insert into {} ({}) values ({})").format(
                    sql.Identifier(table),
                    sql.SQL(", ").join(map(sql.Identifier, columns)),
                    sql.SQL(", ").join(sql.Placeholder() * len(columns)),
                )
                cur.executemany(insert, rows)
        for username, code in school.demo_links.items():
            t = names[code]
            conn.execute(
                "update demo_users set teacher_code = %s, display_name = %s where username = %s",
                (code, f"{t.name} ({t.department})", username),
            )
        conn.execute("set constraints all immediate")  # check the deferred teacher FK now
        conn.execute("alter table demo_users validate constraint demo_users_teacher_linked")
        conn.execute("update snapshot set version = 1, updated_at = now() where id = 1")


def main() -> None:
    school = build_school()
    write_csv(school)
    load(school)
    print(f"Loaded {len(school.students)} students, {len(school.teachers)} teachers, "
          f"{len(school.rooms)} rooms, {len(school.sets)} sets, "
          f"{len(tables(school)['lessons'][1])} lessons, "
          f"{len(tables(school)['enrolments'][1])} enrolments. Snapshot reset to v1.")  # fmt: skip


if __name__ == "__main__":
    main()
