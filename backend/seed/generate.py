"""Builds the synthetic demo school from config/*.yaml and loads it into Supabase.

Run inside the API container:   uv run python -m seed.generate

* A fixed random seed, so every run produces exactly the same school.
* All people are made up; no real student or staff data is used (AGENTS.md). The real school
  is loaded separately from data/private/ (Day 4c); this school is for CI, tests and fallback.
* Loading replaces the whole school in one transaction, clears every request, and resets the
  snapshot to version 1.

Structure (Day 4b, approved 30 Nov 2026), modelled on the real school at its real size:
* G7-8: banded. 2 blocks x 5 bands; the banded subjects are taught to the band. Forms are
  pastoral and mixed across the bands of their block. Languages run in one block per grade:
  P/Q/R-style sets per block plus cross-block (H) sets. EAL replaces English and History.
* G9-10: English is blocked across the year so EAL (which replaces it) can sit beside it;
  sciences and options are blocks; Maths, FPW and PE Core are taught by class.
* IB (ASSUMPTION, replaces the old HL/SL blocks): 6 subject blocks of 5 lessons where HL and
  SL of a subject are taught together, 3 HL-extension blocks of 3, a study block, and TOK and
  PE by class. That gives HL 8 lessons and SL 5.
* Registration: one tutor-group period a day (TG), outside the 50 lessons.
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
    OVERFLOW_TYPES,
    PERIODS,
    REG_PERIODS,
    Room,
    Teacher,
    TimetableFailed,
    day_cycle_order,
    place,
)

SEED = 2027
OUTPUT_DIR = Path(__file__).parent / "output"
SET_TARGET = 25  # planned students per set
IB_GROUP_TARGET = 22  # HL + SL students taught together
# Scenario 8 (BEHAVIOUR.md section 7): a full set whose parallel sets in the same language
# block still have seats.
SCENARIO_8_FULL_SET = "9L2CHI-1"
# Scenario 2: 4 of the Economics class's students are in this Physics HL set, and one of its
# HL-only lessons is held in study time, when the rest of the class is free (D: study = free).
SCENARIO_2_ECONOMICS, SCENARIO_2_PHYSICS = "11ECOHL-1", "11PHYHL-2"
IB_FILL = 0.85  # IB sets ~85% full so placement has seats to find
STUDY_HALL_TARGET = 130
MAX_ATTEMPTS = 1500  # shared-block reshuffles per cohort
MAX_RESTARTS = 30  # whole-timetable restarts when a cohort gets squeezed out
CLASS_TRIES = 500  # subject-order reshuffles for one class before restarting
PART_TIME_MAX_PER_CYCLE = 30  # synthetic: part-timers work 4 days a week

ABBR = {
    # G7-8, IGCSE, FC
    "English": "ENG",
    "Mathematics": "MAT",
    "Science": "SCI",
    "Physical Education": "PE",
    "Geography": "GEO",
    "History": "HIS",
    "Faith, Philosophy & Wellbeing": "FPW",
    "Art": "ART",
    "Drama": "DRA",
    "Music": "MUS",
    "Design & Technology": "DT",
    "English Language + English Literature": "ENG",
    "Biology": "BIO",
    "Chemistry": "CHE",
    "Physics": "PHY",
    "Coordinated Sciences (double award)": "COS",
    "Economics": "ECO",
    "Religious Studies": "RS",
    "Computer Science": "CS",
    "Design Technology": "DT",
    "PE Core": "PEC",
    "Science (Physics, Chemistry, Biology)": "SCI",
    "English (Literature and Language)": "ENG",
    "Humanities: Global Perspectives": "GP",
    "Humanities: History": "HIS",
    "Wellbeing / Religious Education": "WRE",
    "Theory of Knowledge": "TOK",
    "Study periods": "STU",
    # IB
    "English Literature": "ENGLIT",
    "Indonesian Literature": "INDLIT",
    "English Language & Literature": "ENGLL",
    "Chinese Language & Literature": "CHILL",
    "Japanese Language & Literature": "JPNLL",
    "Home Language Language & Literature": "HOMELL",
    "French Language & Literature": "FRELL",
    "Korean Language & Literature": "KORLL",
    "Vietnamese Literature": "VIELIT",
    "Japanese Literature": "JPNLIT",
    "Spanish Language & Literature": "SPALL",
    "Chinese Mandarin B": "CHIB",
    "English B": "ENGB",
    "Spanish B": "SPAB",
    "Home Language B": "HOMEB",
    "Hindi B": "HINB",
    "Indonesian B": "INDB",
    "Malay B": "MALB",
    "Tamil B": "TAMB",
    "Japanese B": "JPNB",
    "French B": "FREB",
    "Korean B": "KORB",
    "French ab initio": "FREAI",
    "Indonesian ab initio": "INDAI",
    "Mandarin ab initio": "MANAI",
    "Spanish ab initio": "SPAAI",
    "Japanese ab initio": "JPNAI",
    "German B": "GERB",
    "Business & Management": "BM",
    "Psychology": "PSY",
    "Environmental Systems & Societies": "ESS",
    "Sports Exercise & Health Science": "SEHS",
    "Mathematics Analysis & Approaches": "MAA",
    "Mathematics Applications & Interpretation": "MAI",
    "Theatre": "THE",
    "Visual Art": "VA",
}

# Short codes for the tiered languages of G7-10 (config: languages.offered).
LANG3 = {
    "Chinese": "CHI",
    "Spanish": "SPA",
    "Hindi": "HIN",
    "Indonesian/Malay": "INM",
    "Tamil": "TAM",
    "French": "FRE",
    "German": "GER",
    "Japanese": "JPN",
    "Korean": "KOR",
    "Vietnamese": "VIE",
}
CROSS_BLOCK = {
    "French",
    "German",
    "Japanese",
    "Korean",
    "Vietnamese",
}  # H sets draw from both G7-8 blocks
# Courses added for the real school on 5 Dec 2026 exist here too but get no synthetic students:
# the synthetic school keeps the choices its scenarios were built on.
SYNTHETIC_TIERS = {"German": ["FL"], "Indonesian/Malay": ["L2"]}
NOT_SYNTHETIC = {"Vietnamese"}
SYNTHETIC_IB_LEVELS = {"English Language & Literature": ["HL"]}

DEPARTMENT = {
    "ENG": "English",
    "ENGLIT": "English",
    "ENGLL": "English",
    "ENGB": "English",
    "MAT": "Mathematics",
    "MAA": "Mathematics",
    "MAI": "Mathematics",
    "SCI": "Science",
    "BIO": "Science",
    "CHE": "Science",
    "PHY": "Science",
    "COS": "Science",
    "SEHS": "Science",
    "GEO": "Humanities",
    "HIS": "Humanities",
    "ECO": "Humanities",
    "RS": "Humanities",
    "GP": "Humanities",
    "BM": "Humanities",
    "PSY": "Humanities",
    "ESS": "Humanities",
    "FPW": "Wellbeing",
    "WRE": "Wellbeing",
    "TOK": "Wellbeing",
    "STU": "Wellbeing",
    "PE": "Physical Education",
    "PEC": "Physical Education",
    "ART": "Art",
    "VA": "Art",
    "MUS": "Music",
    "DRA": "Drama",
    "THE": "Drama",
    "DT": "Design & Technology",
    "CS": "Computer Science",
    "CHI": "Chinese",
    "CHILL": "Chinese",
    "CHIB": "Chinese",
    "MANAI": "Chinese",
    "INM": "Indonesian/Malay",
    "MALB": "Indonesian/Malay",
    "INDLIT": "Indonesian/Malay",
    "INDB": "Indonesian/Malay",
    "INDAI": "Indonesian/Malay",
    "TAM": "Tamil",
    "TAMB": "Tamil",
    "HIN": "Hindi",
    "HINB": "Hindi",
    "SPA": "Spanish",
    "SPAB": "Spanish",
    "SPAAI": "Spanish",
    "SPALL": "Spanish",
    "FRE": "French",
    "FREAI": "French",
    "FREB": "French",
    "FRELL": "French",
    "GER": "German",
    "GERB": "German",
    "JPN": "Japanese",
    "JPNLL": "Japanese",
    "JPNB": "Japanese",
    "JPNLIT": "Japanese",
    "JPNAI": "Japanese",
    "KOR": "Korean",
    "KORLL": "Korean",
    "KORB": "Korean",
    "VIELIT": "Vietnamese",
    "VIE": "Vietnamese",
    "HOMELL": "Home Languages",
    "HOMEB": "Home Languages",
    "EAL": "EAL",
    "REG": "Pastoral",
}

# Room-type categories; must match the keys of thresholds.specialist_rooms in rules.yaml.
CATEGORY = {
    "SCI": "Science",
    "BIO": "Science",
    "CHE": "Science",
    "PHY": "Science",
    "COS": "Science",
    "SEHS": "Science",
    "DT": "Design & Technology",
    "ART": "Art",
    "VA": "Art",
    "MUS": "Music",
    "DRA": "Drama",
    "THE": "Drama",
    "CS": "Computer Science",
    "PE": "Physical Education",
    "PEC": "Physical Education",
}

# IGCSE option block menus: O1 holds the Humanities (1st option); Pathway B's 3rd option
# sits in S3 while Pathway A has Physics there.
O2_MENU = ["Art", "Drama", "Music", "Physical Education", "Computer Science", "Design Technology"]
S3_MENU = ["Economics", "Geography", "History", "Computer Science"]

# IB: which HL-extension block each subject block uses. A student takes exactly one HL from
# each pair, so 3 HL. Pairs follow the real HL pattern (mostly G3/G4 sciences and humanities).
HL_PAIRS = {"X1": ("B1", "B3"), "X2": ("B2", "B4"), "X3": ("B5", "B6")}
HL_BLOCK = {b: x for x, pair in HL_PAIRS.items() for b in pair}

PART_TIME_DEPARTMENTS = [
    "Physical Education",
    "Mathematics",
    "English",
    "Science",
    "Humanities",
    "Chinese",
]

# Cohorts at the real school's size: (code, grade, kind, students, classes, forms).
# G7-8 classes are bands; G7 has the same structure as G8 with fewer forms.
COHORTS = [
    ("G7", 7, "G78", 200, 10, 8),
    ("G8", 8, "G78", 235, 10, 10),
    ("G9", 9, "IGCSE", 216, 9, 9),
    ("G10I", 10, "IGCSE", 188, 8, 8),
    ("G10F", 10, "FC", 40, 2, 2),
    ("G11", 11, "IBDP", 250, 12, 12),
    ("G12", 12, "IBDP", 235, 12, 12),
]
BAND_LETTERS = "PQRSTUVWXY"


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
    home_language: bool = False  # taught as part of the Home Languages Programme

    @property
    def category(self) -> str:
        return CATEGORY.get(self.subject, DEPARTMENT[self.subject])

    @property
    def language_type(self) -> str | None:
        if self.home_language:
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
    class_no: int = 0  # band (G7-8) or class
    form: int = 0
    eal: bool = False
    picks: dict[str, str] = field(default_factory=dict)  # column -> course code

    @property
    def band(self) -> str | None:
        return BAND_LETTERS[self.class_no - 1] if self.programme == "G78" else None

    @property
    def tutor_group(self) -> str:
        return f"{self.grade}{'F' if self.programme == 'FC' else ''}R{self.form}"


@dataclass
class SchoolSet:
    code: str
    course: Course
    grade: int
    cohort: str
    column: str | None  # shared block column; None for a class set or a form
    class_no: int | None
    students: list[str] = field(default_factory=list)
    periods: list[str] = field(default_factory=list)
    teacher: Teacher | None = None
    rooms: dict[str, Room] = field(default_factory=dict)  # period -> room for that lesson
    shares_with: "SchoolSet | None" = None  # an IB SL set taught with this HL set
    sharers: list["SchoolSet"] = field(default_factory=list)
    follows: tuple[str, ...] = ()  # EAL: takes the periods of these class courses
    full: bool = False  # scenario 8: capacity is exactly its current size

    @property
    def size(self) -> int:
        """Students in the room: this set's plus any set taught with it."""
        return len(self.students) + sum(len(s.students) for s in self.sharers)

    @property
    def room(self) -> Room:
        """The default room: the one most of its lessons use."""
        counts = Counter(r.code for r in self.rooms.values())
        code = max(counts, key=lambda c: (counts[c], c))
        return next(r for r in self.rooms.values() if r.code == code)

    @property
    def capacity(self) -> int:
        """Bounded by the smallest room it uses. IB sets ~85% full to leave seats."""
        if self.full:
            return self.size
        room_cap = min(r.capacity for r in self.rooms.values())
        if self.course.level in ("HL", "SL", "ab_initio"):
            return min(room_cap, math.ceil(len(self.students) / IB_FILL))
        return room_cap

    @property
    def min_size(self) -> int:
        return min(8, self.capacity)  # ASSUMPTION threshold


@dataclass
class Cohort:
    code: str
    grade: int
    kind: str  # G78 | IGCSE | FC | IBDP
    size: int
    classes: int
    forms: int
    shared: list[tuple[str, int]]  # block columns in carve order
    class_courses: list[str]  # course codes taught by class (or band)
    composite: dict[str, list[str]] = field(default_factory=dict)  # e.g. SC = S1 + S2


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

    @property
    def joint(self) -> list[tuple[SchoolSet, SchoolSet]]:
        return [(s.shares_with, s) for s in self.sets if s.shares_with is not None]


# ---------------------------------------------------------------- courses


def build_courses(cfg: Config) -> dict[str, Course]:
    courses: dict[str, Course] = {}
    prog = cfg.curriculum.programmes
    home = set(cfg.languages.home_languages)

    def add(code, name, programmes, lessons, subject, set_part, **kw) -> None:
        if code in courses:
            courses[code].programme_codes += [
                p for p in programmes if p not in courses[code].programme_codes
            ]
            return
        courses[code] = Course(code, name, list(programmes), lessons, subject, set_part, **kw)

    def languages(prefix, programmes, lessons, set_prefix="") -> None:
        for lang, tiers in cfg.languages.offered.items():
            for tier in tiers:
                code3 = LANG3[lang]
                add(
                    f"{prefix}-{code3}-{tier}",
                    f"{lang} ({tier})",
                    programmes,
                    lessons,
                    code3,
                    f"{set_prefix}{tier}{code3}",
                    language=lang,
                    home_language=lang in home and tier == "L1",
                )

    def fixed(prefix, programme, set_prefix="") -> None:
        for comp in prog[programme].components:
            if comp.name in ("Language", "Additional Language"):
                continue
            for name in comp.options or [comp.name]:
                add(
                    f"{prefix}-{ABBR[name]}",
                    name,
                    [programme],
                    comp.lessons,
                    ABBR[name],
                    f"{set_prefix}{ABBR[name]}",
                    examined=comp.examined,
                )

    def lang_lessons(programme) -> int:
        return next(
            c.lessons
            for c in prog[programme].components
            if c.name in ("Language", "Additional Language")
        )

    fixed("G78", "G78")
    languages("G78", ["G78"], lang_lessons("G78"))
    for code in ("IGCSE_A", "IGCSE_B"):
        fixed("IG", code)
        languages("IG", [code], lang_lessons(code))
    fixed("FC", "FC", set_prefix="FC")
    languages("FC", ["FC"], lang_lessons("FC"), set_prefix="FC")
    for prefix, programmes, key in (
        ("G78", ["G78"], "G78"),
        ("IG", ["IGCSE_A", "IGCSE_B"], "IGCSE_A"),
        ("FC", ["FC"], "FC"),
    ):
        eal = prog[key].eal
        assert eal, f"{key}: EAL is configured (D2/D3)"
        add(f"{prefix}-EAL", "EAL", programmes, eal.lessons, "EAL", "EAL")

    ib = prog["IBDP"].ib
    assert ib
    for c in cfg.ib.courses:
        for level in c.levels:
            lvl = "ab_initio" if c.ab_initio else level
            suffix = "SL" if level == "SL" else "HL"
            add(
                f"IB-{ABBR[c.name]}-{suffix}",
                c.name,
                ["IBDP"],
                ib.hl_lessons if level == "HL" else ib.sl_lessons,
                ABBR[c.name],
                f"{ABBR[c.name]}{suffix}",
                level=lvl,
                ib_groups=list(c.groups),
                language=c.language,
                home_language=c.language in home and 1 in c.groups,
            )
    for comp in prog["IBDP"].components:
        add(
            f"IB-{ABBR[comp.name]}",
            comp.name,
            ["IBDP"],
            comp.lessons,
            ABBR[comp.name],
            ABBR[comp.name],
            examined=comp.examined,
        )
    add("REG", "Registration", list(prog), len(REG_PERIODS), "REG", "REG", examined=False)
    return courses


def ib_code(name: str, level: str) -> str:
    return f"IB-{ABBR[name]}-{level}"


# ---------------------------------------------------------------- cohorts


def build_cohorts(cfg: Config) -> list[Cohort]:
    prog = cfg.curriculum.programmes

    def lessons(programme: str, name: str) -> int:
        return next(c.lessons for c in prog[programme].components if c.name == name)

    def fixed(programme: str, prefix: str, skip: frozenset[str] = frozenset()) -> list[str]:
        return [
            f"{prefix}-{ABBR[c.name]}"
            for c in prog[programme].components
            if not c.options and c.name not in skip
        ]

    g78 = [("LANG", lessons("G78", "Language"))]
    english = "English Language + English Literature"
    igcse = [
        ("LANG", lessons("IGCSE_A", "Additional Language")),
        ("ENG", lessons("IGCSE_A", english)),
        ("S1", 5),
        ("S2", 5),
        ("S3", 5),
        ("O1", 5),
        ("O2", 5),
    ]
    igcse_class = fixed("IGCSE_A", "IG", frozenset({"Biology", "Chemistry", "Physics", english}))
    fc = [("LANG", lessons("FC", "Additional Language")), ("ARTS", lessons("FC", "The Arts"))]
    ib = prog["IBDP"].ib
    assert ib
    extension = ib.hl_lessons - ib.sl_lessons
    ibdp = (
        [(f"B{n}", ib.sl_lessons) for n in range(1, 7)]
        + [(x, extension) for x in HL_PAIRS]
        + [("STU", lessons("IBDP", "Study periods")), ("PE", lessons("IBDP", "Physical Education"))]
    )
    ib_composite = {f"{b}{x}": [b, x] for x, pair in HL_PAIRS.items() for b in pair}
    # Study and PE are whole-grade blocks (library and sports halls); TOK is taught by class.
    ib_class = fixed("IBDP", "IB", frozenset({"Study periods", "Physical Education"}))
    shapes = {
        "G78": (g78, fixed("G78", "G78"), {}),
        "IGCSE": (igcse, igcse_class, {"SC": ["S1", "S2"]}),
        "FC": (fc, fixed("FC", "FC"), {}),
        "IBDP": (ibdp, ib_class, ib_composite),
    }
    return [
        Cohort(code, grade, kind, size, classes, forms, *shapes[kind])
        for code, grade, kind, size, classes, forms in COHORTS
    ]


# ---------------------------------------------------------------- students


def language_profile(rng: random.Random, cfg: Config) -> tuple[str, str, str]:
    """Residency, MTL status and home language. ~45% SC, ~15% PR, ~40% International."""
    r = rng.random()
    residency = "SC" if r < 0.45 else "PR" if r < 0.60 else "International"
    if residency != "International":
        if rng.random() < 0.08:  # MTL-in-lieu (Hindi is the assumed in-lieu language)
            return residency, "MTL-in-lieu", rng.choice(cfg.languages.mtl_in_lieu)
        return residency, "MTL", rng.choices(cfg.languages.mtl, weights=[75, 15, 10])[0]
    if rng.random() < 0.12:  # a home language taught through the Home Languages Programme
        home = rng.choices(cfg.languages.home_languages, weights=[35, 30, 15, 10, 10])[0]
        return residency, "Not applicable", home
    return (
        residency,
        "Not applicable",
        rng.choices(
            ["English", "Chinese", "Indonesian", "Spanish", "Hindi"], weights=[40, 30, 15, 10, 5]
        )[0],
    )


def school_language(s: Student, rng: random.Random, cfg: Config) -> tuple[str, str]:
    """The language slot of G7-10: (language, tier), from what languages.offered allows."""
    offered = {
        lang: SYNTHETIC_TIERS.get(lang, tiers)
        for lang, tiers in cfg.languages.offered.items()
        if lang not in NOT_SYNTHETIC
    }
    hl = s.home_language or "English"
    if hl == "Chinese":
        tier = rng.choices(["L1", "L2", "FL"], weights=[25, 60, 15])[0]
        return "Chinese", tier if s.mtl_status == "MTL" else "L1"
    if hl in ("Malay", "Indonesian"):
        return "Indonesian/Malay", "L2"
    if hl in ("Tamil", "Hindi"):
        return hl, "L2"
    if hl in offered:  # home languages taught in school (French, German, Japanese, Korean)
        return hl, offered[hl][0]
    if hl == "Spanish":
        return "Spanish", "FL"
    return rng.choices([("Chinese", "FL"), ("Spanish", "FL")], weights=[60, 40])[0]


B1_MENU = {
    "English Language & Literature": 60,
    "English Literature": 20,
    "Indonesian Literature": 3,
    "Spanish Language & Literature": 2,
}
B2_MENU = {
    "Spanish ab initio": 30,
    "Spanish B": 12,
    "French ab initio": 10,
    "French B": 6,
    "English B": 12,
    "Mandarin ab initio": 5,
}
B3_MENU = {
    "Economics": 30,
    "Psychology": 20,
    "Business & Management": 20,
    "History": 10,
    "Geography": 8,
    "Environmental Systems & Societies": 12,
}
B4_MENU = {
    "Biology": 30,
    "Chemistry": 28,
    "Physics": 18,
    "Computer Science": 8,
    "Sports Exercise & Health Science": 6,
    "Design Technology": 4,
}
B5_MENU = {"Mathematics Analysis & Approaches": 60, "Mathematics Applications & Interpretation": 40}
B6_MENU = {
    "Visual Art": 5,
    "Music": 4,
    "Theatre": 4,
    "Economics": 10,
    "Business & Management": 8,
    "Psychology": 8,
    "Biology": 10,
    "Chemistry": 8,
    "Physics": 6,
    "Computer Science": 4,
    "Geography": 4,
    "History": 4,
}
HOME_G1 = {
    "Korean": "Korean Language & Literature",
    "Japanese": "Japanese Language & Literature",
    "French": "French Language & Literature",
    "Vietnamese": "Vietnamese Literature",
}
HOME_G2 = {"Korean": "Korean B", "Japanese": "Japanese B", "French": "French B"}
MTL_G2 = {
    "Chinese": "Chinese Mandarin B",
    "Malay": "Malay B",
    "Tamil": "Tamil B",
    "Hindi": "Hindi B",
}


def ib_picks(s: Student, rng: random.Random, cfg: Config) -> None:
    """Six subjects, one per block; one HL from each HL pair (3 HL + 3 SL)."""
    info = {c.name: c for c in cfg.ib.courses}

    def levels_of(name: str) -> list:
        return SYNTHETIC_IB_LEVELS.get(name, info[name].levels)

    def pick(menu: dict[str, int], exclude: frozenset[str] | set[str] = frozenset()) -> str:
        names = [n for n in menu if n not in exclude]
        return rng.choices(names, weights=[menu[n] for n in names])[0]

    hl, mtl = s.home_language, s.mtl_status
    for _ in range(200):
        blocks = {}
        # Group 1 and Group 2, keeping MTL (SC/PR) and the home language in mind.
        if hl in HOME_G1 and rng.random() < 0.5:
            blocks["B1"] = HOME_G1[hl]
        elif hl == "Chinese" and rng.random() < 0.35:
            blocks["B1"] = "Chinese Language & Literature"
        else:
            blocks["B1"] = pick(B1_MENU)
        g1_lang = info[blocks["B1"]].language
        if mtl in ("MTL", "MTL-in-lieu") and blocks["B1"] != "Chinese Language & Literature":
            assert hl
            blocks["B2"] = MTL_G2[hl]
        elif hl in HOME_G2 and blocks["B1"] != HOME_G1.get(hl) and rng.random() < 0.6:
            blocks["B2"] = HOME_G2[hl]
        elif hl == "Chinese" and blocks["B1"] != "Chinese Language & Literature":
            blocks["B2"] = "Chinese Mandarin B"
        else:
            # No ab initio in the student's own language; never the Group 1 language twice.
            blocks["B2"] = pick(B2_MENU, {n for n in B2_MENU if info[n].language in (hl, g1_lang)})
        blocks["B3"] = pick(B3_MENU)
        blocks["B4"] = pick(B4_MENU)
        blocks["B5"] = pick(B5_MENU)
        blocks["B6"] = pick(B6_MENU, {blocks["B3"], blocks["B4"]})
        # One HL per pair, where the course offers HL; weights follow the real HL pattern.
        levels = {}
        for first, second in HL_PAIRS.values():
            can = [b for b in (first, second) if "HL" in levels_of(blocks[b])]
            if not can:
                break
            weight = {"B1": 15, "B3": 85, "B2": 15, "B4": 85, "B5": 45, "B6": 55}
            chosen = rng.choices(can, weights=[weight[b] for b in can])[0]
            for b in (first, second):
                levels[b] = "HL" if b == chosen else "SL"
        if len(levels) == 6 and all(lvl in levels_of(blocks[b]) for b, lvl in levels.items()):
            break
    else:
        raise RuntimeError(f"{s.cohort}: no valid IB combination")
    for b, name in blocks.items():
        s.picks[b] = ib_code(name, levels[b])
    s.picks["STU"] = "IB-STU"
    s.picks["PE"] = "IB-PE"


def build_students(cfg: Config, cohorts: list[Cohort], rng: random.Random) -> list[Student]:
    igcse = cfg.curriculum.programmes["IGCSE_A"]
    assert igcse.option_rules
    rules = igcse.option_rules
    fc_arts = next(
        c.options for c in cfg.curriculum.programmes["FC"].components if c.name == "The Arts"
    )
    assert fc_arts
    students: list[Student] = []
    for cohort in cohorts:
        members = []
        for i in range(cohort.size):
            residency, mtl, home = language_profile(rng, cfg)
            name = f"{rng.choice(FIRST_NAMES)} {rng.choice(SURNAMES)}"
            pathway = None
            programme = {"G78": "G78", "FC": "FC", "IBDP": "IBDP"}.get(cohort.kind, "")
            if cohort.kind == "IGCSE":
                pathway = "A" if i < round(0.62 * cohort.size) else "B"
                programme = f"IGCSE_{pathway}"
            s = Student(
                "", name, cohort.grade, programme, pathway, residency, mtl, home, cohort.code
            )
            prefix = {"G78": "G78", "IGCSE": "IG", "FC": "FC"}.get(cohort.kind)
            if cohort.kind == "IBDP":
                ib_picks(s, rng, cfg)
            else:
                lang, tier = school_language(s, rng, cfg)
                s.picks["LANG"] = f"{prefix}-{LANG3[lang]}-{tier}"
            if cohort.kind == "IGCSE":
                # Option block menus. Every pick is allowed by the option rules: 1st a
                # Humanity, the rest from later_from, no duplicates.
                first = rng.choice(rules.first_from)
                second = rng.choice([o for o in O2_MENU if o in rules.later_from])
                s.picks["O1"] = f"IG-{ABBR[first]}"
                s.picks["O2"] = f"IG-{ABBR[second]}"
                s.picks["ENG"] = "IG-ENG"
                if pathway == "A":
                    s.picks |= {"S1": "IG-BIO", "S2": "IG-CHE", "S3": "IG-PHY"}
                else:
                    third = rng.choice([o for o in S3_MENU if o not in (first, second)])
                    s.picks |= {"SC": "IG-COS", "S3": f"IG-{ABBR[third]}"}
            if cohort.kind == "FC":
                s.picks["ARTS"] = f"FC-{ABBR[rng.choice(fc_arts)]}"
            members.append(s)
        assign_groups(cohort, members, rng)
        students += members
    for n, s in enumerate(students, 1):
        s.id = f"S{n:04d}"
    return students


def assign_groups(cohort: Cohort, members: list[Student], rng: random.Random) -> None:
    """Bands or classes, forms, and EAL."""
    rng.shuffle(members)
    for i, s in enumerate(members):
        s.class_no = i % cohort.classes + 1
    if cohort.kind == "G78":
        # Forms are pastoral: each belongs to one block and mixes all of that block's bands.
        half = cohort.classes // 2
        per_block = cohort.forms // 2
        for block in (0, 1):
            in_block = [s for s in members if (s.class_no - 1) // half == block]
            rng.shuffle(in_block)  # else forms and bands share one cycle: one band per form
            for i, s in enumerate(in_block):
                s.form = block * per_block + i % per_block + 1
        # D2: EAL in the first band of each block (bands P and U), mostly new arrivals.
        for band in (1, half + 1):
            for s in [s for s in members if s.class_no == band][:6]:
                s.eal = True
    else:
        for s in members:
            s.form = s.class_no
    if cohort.kind == "IGCSE":
        # D3: EAL replaces English; EAL sits beside the English block.
        for s in [s for s in members if s.home_language not in ("English",)][:15]:
            s.eal = True
            s.picks["ENG"] = "IG-EAL"


# ---------------------------------------------------------------- sets


def build_sets(
    courses: dict[str, Course], cohorts: list[Cohort], students: list[Student], cfg: Config
) -> list[SchoolSet]:
    sets: list[SchoolSet] = []
    numbers: dict[tuple[int, str], int] = defaultdict(int)
    eal = cfg.curriculum.programmes["G78"].eal
    assert eal
    eal_replaces = {f"G78-{ABBR[name]}" for name in eal.replaces}

    def new_set(cohort: Cohort, course: Course, column, class_no, ids) -> SchoolSet:
        numbers[(cohort.grade, course.set_part)] += 1
        n = numbers[(cohort.grade, course.set_part)]
        sset = SchoolSet(
            f"{cohort.grade}{course.set_part}-{n}",
            course,
            cohort.grade,
            cohort.code,
            column,
            class_no,
            sorted(ids),
        )
        sets.append(sset)
        return sset

    for cohort in cohorts:
        members = sorted((s for s in students if s.cohort == cohort.code), key=lambda s: s.id)
        for class_no in range(1, cohort.classes + 1):
            in_class = [s for s in members if s.class_no == class_no]
            for code in cohort.class_courses:
                ids = [s.id for s in in_class if not (s.eal and code in eal_replaces)]
                new_set(cohort, courses[code], None, class_no, ids)
            eal_ids = [s.id for s in in_class if s.eal and cohort.kind == "G78"]
            if eal_ids:  # takes the English and History periods of its band
                new_set(cohort, courses["G78-EAL"], None, class_no, eal_ids).follows = tuple(
                    sorted(eal_replaces)
                )

        demand: dict[tuple[str, str, str], list[str]] = defaultdict(list)
        for s in members:
            for column, code in s.picks.items():
                group = ""
                if column == "LANG" and cohort.kind == "G78":
                    lang = courses[code].language
                    half = cohort.classes // 2
                    group = "H" if lang in CROSS_BLOCK else "AB"[(s.class_no - 1) // half]
                demand[(column, code, group)].append(s.id)
        for (column, code, _), ids in sorted(demand.items()):
            if cohort.kind == "IBDP" and column.startswith("B"):
                continue  # IB subject blocks: HL and SL taught together, below
            target = STUDY_HALL_TARGET if code in ("IB-STU", "IB-PE") else SET_TARGET
            n = math.ceil(len(ids) / target)
            for k in range(n):
                new_set(cohort, courses[code], column, None, ids[k::n])

        if cohort.kind == "IBDP":
            for block in (f"B{n}" for n in range(1, 7)):
                by_subject: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
                for s in members:
                    code = s.picks[block]
                    by_subject[code.rsplit("-", 1)[0]][code.rsplit("-", 1)[1]].append(s.id)
                for subject, by_level in sorted(by_subject.items()):
                    total = sum(len(v) for v in by_level.values())
                    groups = math.ceil(total / IB_GROUP_TARGET)
                    for g in range(groups):
                        hl_ids = by_level.get("HL", [])[g::groups]
                        sl_ids = by_level.get("SL", [])[g::groups]
                        host = None
                        if hl_ids:  # HL meets in the block and in its extension block
                            host = new_set(
                                cohort,
                                courses[f"{subject}-HL"],
                                f"{block}{HL_BLOCK[block]}",
                                None,
                                hl_ids,
                            )
                        if sl_ids:
                            sl = new_set(cohort, courses[f"{subject}-SL"], block, None, sl_ids)
                            if host:
                                sl.shares_with = host
                                host.sharers.append(sl)

        for form in range(1, cohort.forms + 1):
            ids = [s.id for s in members if s.form == form]
            new_set(cohort, courses["REG"], None, None, ids).class_no = -form
    return sets


# ---------------------------------------------------------------- staff and rooms


def build_rooms() -> list[Room]:
    rooms = [Room(f"L{n:02d}", "Science", 26, "Science Lab") for n in range(1, 25)]
    specialist = [
        ("ART", "Arts", "Art", 4, 26),
        ("DT", "Design", "D&T", 3, 26),
        ("MUS", "Arts", "Music", 4, 26),
        ("ICT", "Tech", "ICT", 4, 26),
        ("GYM", "Sports", "Gym", 4, 30),
        ("DRA", "Arts", "Drama", 3, 28),
        ("POOL", "Sports", "Pool", 1, 30),
    ]
    for prefix, block, kind, count, cap in specialist:
        rooms += [Room(f"{prefix}{n}", block, cap, kind) for n in range(1, count + 1)]
    rooms += [
        Room("LIBRARY", "Central", STUDY_HALL_TARGET, "General"),
        Room("HALL", "Central", STUDY_HALL_TARGET, "General"),  # IB study halls
        Room("SHALL1", "Sports", STUDY_HALL_TARGET, "Gym"),
        Room("SHALL2", "Sports", STUDY_HALL_TARGET, "Gym"),
    ]  # sports halls, IB PE
    general_caps = [28] * 40 + [26] * 29
    for n, cap in enumerate(general_caps):
        floor, num = divmod(n, 20)
        rooms.append(Room(f"{floor + 1}G{num + 1:02d}", f"Floor {floor + 1}", cap, "General"))
    assert len(rooms) == 120
    return rooms


def build_teachers(cfg: Config, sets: list[SchoolSet], rng: random.Random) -> list[Teacher]:
    t = cfg.rules.thresholds
    load: dict[str, int] = defaultdict(int)
    courses_of: dict[str, set[str]] = defaultdict(set)
    concurrent: dict[tuple[str, str, str], int] = defaultdict(int)
    for s in sets:
        if s.course.code in ("REG", "IB-TOK"):
            continue  # tutors and TOK teachers are drawn from all staff
        dept = DEPARTMENT[s.course.subject]
        courses_of[dept].add(s.course.code)
        if s.shares_with is not None:
            continue  # taught with its HL set: no extra teaching
        load[dept] += s.course.lessons
        if s.column:
            concurrent[(dept, s.cohort, s.column)] += 1
    teachers: list[Teacher] = []
    for dept in sorted(load):
        peak = max((n for (d, _, _), n in concurrent.items() if d == dept), default=1)
        count = max(math.ceil(load[dept] / 22) + 1, peak + 1)
        for k in range(count):
            part_time = dept in PART_TIME_DEPARTMENTS and k == count - 1
            day = rng.choice(DAY_NAMES)
            teachers.append(
                Teacher(
                    code=f"T{len(teachers) + 1:03d}",
                    name=f"{rng.choice(FIRST_NAMES)} {rng.choice(SURNAMES)}",
                    department=dept,
                    can_teach=sorted(courses_of[dept] | {"IB-TOK"}),
                    max_per_day=t.teacher_max_per_day,
                    max_per_cycle=PART_TIME_MAX_PER_CYCLE if part_time else t.teacher_max_per_cycle,
                    unavailable={p for p in PERIODS if f"-{day.upper()}-" in p}
                    if part_time
                    else set(),
                )
            )
    return teachers


# ---------------------------------------------------------------- timetable


def timetable(cfg: Config, cohorts, sets, teachers, rooms, rng):
    """Three phases. Shared blocks are the rigid part, so all cohorts' blocks go first. Class
    subjects are fitted around them, one class at a time. Then every form gets a tutor and a
    room for the daily registration period."""
    specialist = cfg.rules.thresholds.specialist_rooms
    blocks: dict[str, tuple[int, list[str]]] = {}
    remainders: dict[str, list[str]] = {}
    rank = {"IBDP": 0, "IGCSE": 1, "G78": 2, "FC": 3}
    ordered = sorted(cohorts, key=lambda c: (rank[c.kind], c.code))

    # Room demand is balanced per room type: each set needs a room of its group (a specialist
    # category, or "General"), and a group's demand in a period is compared with its rooms.
    def group(s: SchoolSet) -> str:
        return s.course.category if s.course.category in specialist else "General"

    capacity = {g: sum(r.type in types for r in rooms) for g, types in specialist.items()}
    capacity["General"] = sum(r.type in OVERFLOW_TYPES for r in rooms)
    # Booked by placed blocks, plus the expected share of class lessons still to come.
    load: dict[tuple[str, str], float] = defaultdict(float)

    def class_share(cohort: Cohort, remainder: int) -> dict[str, float]:
        share: dict[str, float] = defaultdict(float)
        for s in sets:
            if s.cohort == cohort.code and s.class_no == 1 and not s.follows:
                share[group(s)] += cohort.classes * s.course.lessons / remainder
        return share

    for cohort in ordered:  # phase 1: shared blocks
        shared = [s for s in sets if s.cohort == cohort.code and s.column]
        share = class_share(cohort, 50 - sum(n for _, n in cohort.shared))
        last: Exception | None = None
        for _ in range(MAX_ATTEMPTS):
            base = day_cycle_order(rng)
            # Shuffle the column order (S1 and S2 stay adjacent: SC spans both).
            units = [[c] for c in cohort.shared if c[0] not in ("S1", "S2")]
            if any(c[0] == "S1" for c in cohort.shared):
                units.append([c for c in cohort.shared if c[0] in ("S1", "S2")])
            rng.shuffle(units)
            best = None
            for shift in range(len(base)):
                order = base[shift:] + base[:shift]
                columns, pos = {}, 0
                for column, n in (c for unit in units for c in unit):
                    columns[column] = order[pos : pos + n]
                    pos += n
                for name, parts in cohort.composite.items():
                    columns[name] = [p for part in parts for p in columns[part]]
                # Keep the most crowded room type, in its busiest period, as quiet as
                # possible: spreads labs, studios and classrooms across the cycle.
                extra: dict[tuple[str, str], float] = defaultdict(float)
                for s in shared:
                    if s.shares_with is None:
                        for p in columns[s.column or ""]:
                            extra[(group(s), p)] += 1
                for g, n in share.items():
                    for p in order[pos:]:
                        extra[(g, p)] += n
                worst = max((load[k] + v) / capacity[k[0]] for k, v in extra.items())
                score = (worst, rng.random())
                if best is None or score < best[0]:
                    best = (score, order, columns, pos)
            assert best
            _, order, columns, pos = best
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
            if s.shares_with is None:
                for p in s.periods:
                    load[(group(s), p)] += 1
        for g, n in share.items():
            for p in order[pos:]:
                load[(g, p)] += n
        for column, periods in columns.items():
            if any(s.column == column for s in shared):
                blocks[f"{cohort.code}-{column}"] = (cohort.grade, periods)

    for cohort in ordered:  # phase 2: class subjects, one class (or band) at a time
        remainder = remainders[cohort.code]
        for class_no in range(1, cohort.classes + 1):
            class_sets = [s for s in sets if s.cohort == cohort.code and s.class_no == class_no]
            carved = [s for s in class_sets if not s.follows]
            for _ in range(CLASS_TRIES):
                rng.shuffle(carved)
                at = 0
                for s in carved:
                    s.periods = remainder[at : at + s.course.lessons]
                    at += s.course.lessons
                assert at == len(remainder), f"{cohort.code}: class subjects don't fill 50"
                for s in class_sets:
                    if s.follows:  # EAL takes the English and History periods of its band
                        s.periods = [
                            p for c in carved if c.course.code in s.follows for p in c.periods
                        ]
                try:
                    place(class_sets, teachers, rooms, specialist)
                    break
                except TimetableFailed as failure:
                    last = failure
            else:
                raise RuntimeError(f"{cohort.code} class {class_no}: no timetable: {last}")

    # Phase 3: registration. Each form gets its own tutor and a room for every TG period.
    tutors = sorted(teachers, key=lambda t: (len(t.busy), t.code))
    tutor_rooms = sorted(
        (r for r in rooms if r.type not in ("Gym", "Pool")),
        key=lambda r: (r.type != "General", r.capacity, r.code),
    )
    for i, s in enumerate(x for x in sets if x.course.code == "REG"):
        room = next(
            r for r in tutor_rooms if r.capacity >= s.size and not r.busy & set(REG_PERIODS)
        )
        s.periods, s.teacher = list(REG_PERIODS), tutors[i]
        s.rooms = dict.fromkeys(REG_PERIODS, room)
        room.busy |= set(REG_PERIODS)
        tutors[i].busy |= set(REG_PERIODS)
    return blocks


def _free_room(by_code: dict[str, SchoolSet], rooms: list[Room], room: Room, period: str) -> bool:
    """Free `room` at `period` by moving whoever is in it to a free room of the same type."""
    if period not in room.busy:
        return True
    users = [s for s in by_code.values() if s.rooms.get(period) is room]
    size = max(s.size for s in users)
    spare = next(
        (
            r
            for r in rooms
            if r.type == room.type and r.capacity >= size and period not in r.busy and r is not room
        ),
        None,
    )
    if spare is None:
        return False
    for s in users:
        s.rooms[period] = spare
    room.busy.discard(period)
    spare.busy.add(period)
    return True


def scenario_2(by_code: dict[str, SchoolSet], rooms: list[Room]) -> str:
    """Set up scenario 2; returns the study period the Physics lesson moves into."""
    eco, phy = by_code[SCENARIO_2_ECONOMICS], by_code[SCENARIO_2_PHYSICS]
    cls = set(eco.students)
    # Same column, same periods: swapping students between these sets changes no timetable.
    for other in [s for s in by_code.values() if s.course is phy.course and s is not phy]:
        if other.column != phy.column:
            continue
        for sid in [x for x in other.students if x in cls]:
            out = next(x for x in phy.students if x not in cls)
            other.students[other.students.index(sid)] = out
            phy.students[phy.students.index(out)] = sid
    assert len(cls & set(phy.students)) == 4, "scenario 2 needs exactly 4 shared students"

    assert phy.teacher and eco.teacher
    study = sorted(by_code["11STU-1"].periods)
    shared = {p for s in phy.sharers for p in s.periods}
    eco_shared = {p for s in eco.sharers for p in s.periods}
    for target in study:
        day = target.rsplit("-", 1)[0]
        for source in [p for p in phy.periods if p not in shared]:
            room = phy.rooms[source]
            teachers = (phy.teacher, eco.teacher)
            if target in room.busy or any(
                target in t.busy | t.unavailable
                or sum(p.startswith(day) for p in t.busy) >= t.max_per_day
                for t in teachers
            ):
                continue
            if sum(p.startswith(day) for p in phy.periods) >= 2:
                continue
            if sum(p.startswith(day) for p in eco.periods) >= 2:
                continue  # scenario 2 should fail on STUDENTS_FREE alone
            eco_room = eco.rooms[next(p for p in eco.periods if p not in eco_shared)]
            if not _free_room(by_code, rooms, eco_room, target):
                continue
            # A new list: sets in one block share the same periods list object.
            phy.periods = [target if p == source else p for p in phy.periods]
            phy.rooms[target] = phy.rooms.pop(source)
            room.busy = (room.busy - {source}) | {target}
            phy.teacher.busy = (phy.teacher.busy - {source}) | {target}
            return target
    raise RuntimeError("no study period fits scenario 2")


def build_school(seed: int = SEED) -> School:
    cfg = load_config(settings.config_dir)
    rng = random.Random(seed)
    courses = build_courses(cfg)
    cohorts = build_cohorts(cfg)
    students = build_students(cfg, cohorts, rng)
    sets = build_sets(courses, cohorts, students, cfg)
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
    by_code[SCENARIO_8_FULL_SET].full = True
    scenario_2(by_code, rooms)
    part_time_pe = next(
        t for t in teachers if t.department == "Physical Education" and t.unavailable
    )
    links = {}
    for username, set_code in [
        ("teacher01", "9CHE-1"),
        ("teacher02", "11ECOHL-1"),
        ("teacher03", "7GEO-2"),  # scenario 3: teaches both 7GEO-2 and 7HIS-2 (day 12 fix)
        ("teacher04", "9ENG-1"),
    ]:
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
    all_languages = list(
        dict.fromkeys(
            langs.school_languages + list(langs.offered) + langs.home_languages + ["English"]
        )
    )
    slots = []
    for code, programme in cfg.curriculum.programmes.items():
        slots += [(code, c.name, c.options, True) for c in programme.components if c.options]
    slots += [("IBDP", f"Group {g}", [name], True) for g, name in cfg.ib.groups.items()]
    periods = [
        (p, p[0], next(d for d in DAY_NAMES if d.upper() in p), int(p[-1]), "lesson")
        for p in PERIODS
    ]
    periods += [
        (p, p[0], next(d for d in DAY_NAMES if d.upper() in p), 0, "registration")
        for p in REG_PERIODS
    ]
    return {
        "programmes": (
            ["code", "name", "grades", "total_lessons"],
            [
                (code, p.name, p.grades, p.total_lessons)
                for code, p in cfg.curriculum.programmes.items()
            ],
        ),
        "courses": (
            [
                "code",
                "name",
                "programme_codes",
                "level",
                "ib_groups",
                "lessons_per_cycle",
                "category",
                "language_type",
                "examined",
                "language",
            ],
            [
                (
                    c.code,
                    c.name,
                    c.programme_codes,
                    c.level,
                    c.ib_groups,
                    c.lessons,
                    c.category,
                    c.language_type,
                    c.examined,
                    c.language,
                )
                for c in school.courses.values()
            ],
        ),
        "languages": (
            ["name", "is_mtl_approved", "offered_in_school", "home_language_only"],
            [
                (
                    name,
                    name in langs.mtl,
                    name in langs.school_languages or name in langs.offered or name == "English",
                    name in langs.home_languages and name not in langs.offered,
                )
                for name in all_languages
            ],
        ),
        "selection_slots": (["programme_code", "slot", "allowed_categories", "required"], slots),
        "periods": (["id", "week", "day", "period", "kind"], periods),
        "rooms": (
            ["code", "block", "capacity", "type"],
            [(r.code, r.block, r.capacity, r.type) for r in school.rooms],
        ),
        "teachers": (
            [
                "code",
                "name",
                "department",
                "can_teach",
                "max_per_day",
                "max_per_cycle",
                "unavailable_periods",
                "is_external_tutor",
            ],
            [
                (
                    t.code,
                    t.name,
                    t.department,
                    t.can_teach,
                    t.max_per_day,
                    t.max_per_cycle,
                    sorted(t.unavailable),
                    t.is_external_tutor,
                )
                for t in school.teachers
            ],
        ),
        "blocks": (
            ["code", "grade", "periods"],
            [(code, grade, periods) for code, (grade, periods) in school.blocks.items()],
        ),
        "sets": (
            [
                "code",
                "course_code",
                "grade",
                "block_code",
                "teacher_code",
                "default_room_code",
                "capacity",
                "min_size",
            ],
            [
                (
                    s.code,
                    s.course.code,
                    s.grade,
                    f"{s.cohort}-{s.column}" if s.column else None,
                    s.teacher.code if s.teacher else None,
                    s.room.code,
                    s.capacity,
                    s.min_size,
                )
                for s in school.sets
            ],
        ),
        "joint_sets": (
            ["set_a", "set_b", "reason"],
            [
                (min(a.code, b.code), max(a.code, b.code), "IB HL and SL taught together")
                for a, b in school.joint
            ],
        ),
        "lessons": (
            ["set_code", "period_id", "teacher_code", "room_code"],
            [
                (s.code, p, s.teacher.code, s.rooms[p].code)
                for s in school.sets
                if s.teacher
                for p in s.periods
            ],
        ),
        "students": (
            [
                "id",
                "name",
                "grade",
                "programme_code",
                "pathway",
                "residency",
                "mtl_status",
                "home_language",
                "tutor_group",
                "band",
            ],
            [
                (
                    s.id,
                    s.name,
                    s.grade,
                    s.programme,
                    s.pathway,
                    s.residency,
                    s.mtl_status,
                    s.home_language,
                    s.tutor_group,
                    s.band,
                )
                for s in school.students
            ],
        ),
        "enrolments": (
            ["student_id", "set_code", "fee_applies", "source"],
            [
                (
                    sid,
                    s.code,
                    s.course.home_language and cfg.languages.home_language_programme.fee_applies,
                    "seed",
                )
                for s in school.sets
                for sid in s.students
            ],
        ),
    }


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


CLEAR_ORDER = [
    "change_list",
    "audit_log",
    "change_requests",
    "student_selections",
    "enrolments",
    "lessons",
    "joint_sets",
    "sets",
    "blocks",
    "students",
    "teachers",
    "rooms",
    "periods",
    "selection_slots",
    "courses",
    "languages",
    "programmes",
]


def load(school: School, keep_audit: bool = False) -> None:
    names = {t.code: t for t in school.teachers}
    links = {
        user: (code, f"{names[code].name} ({names[code].department})")
        for user, code in school.demo_links.items()
    }
    load_tables(tables(school), links, keep_audit)


def load_tables(
    rows: dict[str, tuple[list[str], list[tuple]]], links: dict, keep_audit: bool = False
) -> None:
    """Replace the whole demo school in one transaction; on any error nothing changes.
    links: demo username -> (teacher code, display name). The demo reset keeps the audit log
    (its request links become null)."""
    with connect() as conn:
        conn.execute("set local statement_timeout = 0")
        for table in CLEAR_ORDER:
            if keep_audit and table == "audit_log":
                continue
            conn.execute(sql.SQL("delete from {}").format(sql.Identifier(table)))
        conn.execute("alter sequence change_request_seq restart")
        with conn.cursor() as cur:
            for table, (columns, values) in rows.items():
                insert = sql.SQL("insert into {} ({}) values ({})").format(
                    sql.Identifier(table),
                    sql.SQL(", ").join(map(sql.Identifier, columns)),
                    sql.SQL(", ").join(sql.Placeholder() * len(columns)),
                )
                cur.executemany(insert, values)
        for username, (code, display) in links.items():
            conn.execute(
                "update demo_users set teacher_code = %s, display_name = %s where username = %s",
                (code, display, username),
            )
        conn.execute("set constraints all immediate")  # check the deferred teacher FK now
        conn.execute("alter table demo_users validate constraint demo_users_teacher_linked")
        conn.execute("update snapshot set version = 1, updated_at = now() where id = 1")


def main() -> None:
    school = build_school()
    write_csv(school)
    load(school)
    t = tables(school)
    print(
        f"Loaded {len(school.students)} students, {len(school.teachers)} teachers, "
        f"{len(school.rooms)} rooms, {len(school.sets)} sets "
        f"({len(t['joint_sets'][1])} joint pairs), {len(t['lessons'][1])} lessons, "
        f"{len(t['enrolments'][1])} enrolments. Snapshot reset to v1."
    )


if __name__ == "__main__":
    main()
