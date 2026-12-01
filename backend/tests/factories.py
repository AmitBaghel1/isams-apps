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
    course("IG-BIO", "Biology", 5, category="Science"),
    course("IG-COS", "Coordinated Sciences (double award)", 10, category="Science"),
]


def ib(code, name, level, groups, language=None) -> Course:
    lessons = 8 if level == "HL" else 5
    return course(
        code, name, lessons, programmes=("IBDP",), language=language, level=level, groups=groups
    )


COURSES += [
    ib("IB-ENGLIT-SL", "English Literature", "SL", (1,), "English"),
    ib("IB-ENGLIT-HL", "English Literature", "HL", (1,), "English"),
    ib("IB-CHILL-HL", "Chinese Language & Literature", "HL", (1,), "Chinese"),
    ib("IB-CHIB-SL", "Chinese Mandarin B", "SL", (2,), "Chinese"),
    ib("IB-SPAAI-SL", "Spanish ab initio", "ab_initio", (2,), "Spanish"),
    ib("IB-ECO-HL", "Economics", "HL", (3,)),
    ib("IB-ECO-SL", "Economics", "SL", (3,)),
    ib("IB-PSY-SL", "Psychology", "SL", (3,)),
    ib("IB-ESS-HL", "Environmental Systems & Societies", "HL", (3, 4)),
    ib("IB-BIO-HL", "Biology", "HL", (4,)),
    ib("IB-BIO-SL", "Biology", "SL", (4,)),
    ib("IB-CHE-HL", "Chemistry", "HL", (4,)),
    ib("IB-PHY-HL", "Physics", "HL", (4,)),
    ib("IB-MAA-HL", "Mathematics Analysis & Approaches", "HL", (5,)),
    ib("IB-MAA-SL", "Mathematics Analysis & Approaches", "SL", (5,)),
    ib("IB-MAI-SL", "Mathematics Applications & Interpretation", "SL", (5,)),
    ib("IB-VA-SL", "Visual Art", "SL", (6,)),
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
