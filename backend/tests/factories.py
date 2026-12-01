"""Tiny hand-made States for rule tests (no database)."""

from app.state import Course, SchoolSet, State, Student


def course(
    code,
    name,
    lessons,
    *,
    programmes=("IGCSE_A", "IGCSE_B"),
    language=None,
    language_type=None,
    category="General",
    level="none",
    groups=(),
) -> Course:
    return Course(
        code,
        name,
        tuple(programmes),
        lessons,
        category,
        language,
        language_type or ("school" if language else None),
        level,
        tuple(groups),
    )


COURSES = [
    course("IG-CHI-L2", "Chinese (L2)", 6, language="Chinese"),
    course("IG-INM-L2", "Indonesian/Malay (L2)", 6, language="Indonesian/Malay"),
    course("IG-SPA-FL", "Spanish (FL)", 6, language="Spanish"),
    course("IG-HIN-L2", "Hindi (L2)", 6, language="Hindi"),
    course(
        "IG-FRE-L1", "French (L1)", 6, language="French", language_type="home_language_programme"
    ),
    course("IG-ECO", "Economics", 5),
    course("IG-HIS", "History", 5),
    course("IG-ART", "Art", 5, category="Art"),
    course("IG-MUS", "Music", 5, category="Music"),
    course("IG-DRA", "Drama", 5, category="Drama"),
    course("IG-GEO", "Geography", 5),  # deliberately has no set this year
    course("FC-ART", "Art", 4, programmes=("FC",), category="Art"),
    course("FC-MUS", "Music", 4, programmes=("FC",), category="Music"),
    course("FC-CHI-L2", "Chinese (L2)", 6, programmes=("FC",), language="Chinese"),
]


def state(students=()) -> State:
    courses = {c.code: c for c in COURSES}
    sets = {
        f"{c.code}-1": SchoolSet(f"{c.code}-1", c.code, 9, None, "T001", "R1", 25, 8)
        for c in COURSES
        if c.code != "IG-GEO"
    }
    return State(
        version=1,
        courses=courses,
        students={s.id: s for s in students},
        sets=sets,
        enrolments=frozenset(),
        lessons=(),
        joint=frozenset(),
    )


def student(
    sid="S0001", grade=9, programme="IGCSE_A", residency="SC", mtl="MTL", home="Chinese"
) -> Student:
    return Student(sid, grade, programme, None, residency, mtl, home, None, f"{grade}R1")
