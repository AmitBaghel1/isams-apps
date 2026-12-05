"""Day 4c, class-list half: reads the iSAMS class lists in data/private/ into a demo school.

Run inside the API container:   uv run python -m seed.import_real
It prints a load report only. Lessons and rooms come from the teacher timetable export, which
hasn't arrived yet, so nothing is loaded into the database by this step.

* Real set codes, courses and teacher initials are kept (owner decision, 5 Dec 2026).
* Real student IDs never leave this module: each student gets a synthetic ID and name.
* Residency, MTL status, home language are not in the export; they're derived from the
  languages a student takes, so they're synthetic but consistent with the enrolments.
* Grade 7 isn't in the export; it mirrors Grade 8 (owner: "grade 7 has same structure as
  grade 8"), with synthetic students and teachers left for the timetable export.
"""

import csv
import random
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from app.config import load_config
from app.settings import settings
from seed.generate import SEED, Course, build_courses
from seed.names import FIRST_NAMES, SURNAMES

PRIVATE_DIR = settings.config_dir.parent / "data" / "private"
CLASS_LIST = "class_lists.csv"

G78 = {
    "Maths": "MAT", "Eng": "ENG", "Sci": "SCI", "PE": "PE", "Geo": "GEO", "Hist": "HIS",
    "FPW": "FPW", "Art": "ART", "Drama": "DRA", "Music": "MUS", "DTech": "DT", "EAL": "EAL",
}  # fmt: skip
IGCSE = {
    "Maths": "MAT", "Eng": "ENG", "EAL": "EAL", "Bio": "BIO", "Chem": "CHE", "Phys": "PHY",
    "CoBio": "COS", "CoChem": "COS", "CoPhys": "COS", "Econ": "ECO", "Geog": "GEO",
    "Hist": "HIS", "RStud": "RS", "Art": "ART", "Drama": "DRA", "Music": "MUS",
    "ComSci": "CS", "DTech": "DT",
}  # fmt: skip
IB = {
    "Art": "VA", "Bio": "BIO", "Bus": "BM", "Chem": "CHE", "ChiB": "CHIB", "ChiLL": "CHILL",
    "CnLL": "CHILL", "ComSci": "CS", "DTech": "DT", "ESS": "ESS", "Econ": "ECO",
    "EnLL": "ENGLL", "EnLit": "ENGLIT", "EngB": "ENGB", "Geog": "GEO", "Hist": "HIS",
    "JpnB": "JPNB", "Maths": "MAA", "MathAI": "MAI", "Music": "MUS", "Phys": "PHY",
    "Psych": "PSY", "SEHS": "SEHS", "SpaB": "SPAB", "Thtre": "THE", "FreB": "FREB",
    "FreLL": "FRELL", "HindiB": "HINB", "IndLit": "INDLIT", "JpnLL": "JPNLL", "KorB": "KORB",
    "MalayB": "MALB", "SpaAb": "SPAAI", "JpnAb": "JPNAI", "VietLit": "VIELIT",
}  # fmt: skip
# Owner, 5 Dec 2026: "use your guesses"; each is listed in the report as guessed.
GUESSED = {
    "EngLC": "ENG", "PhysEd": "PE",  # IGCSE
    "Eng": "ENGB", "Spa": "SPAB", "Kor": "KORLL", "Hindi": "HINB", "Tamil": "TAMB",
    "JpnL": "JPNLIT", "ChiB1": "CHIB",  # IB: the code doesn't say B, Lang & Lit or ab initio
}  # fmt: skip
# Not in the curriculum: loaded as unexamined support courses once the timetable gives
# their lesson counts.
SUPPORT = {"CoSkill": "IG-COSKILL", "LCSStudy": "IG-LCSSTUDY"}
LANG = {
    "Chi": "CHI", "Fre": "FRE", "Germ": "GER", "Jpn": "JPN", "Jap": "JPN", "Spa": "SPA",
    "Hindi": "HIN", "InMy": "INM", "Tamil": "TAM", "Kor": "KOR",
}  # fmt: skip
MTL_LANGUAGES = {
    "Chinese": "Chinese",
    "Indonesian/Malay": "Malay",
    "Malay": "Malay",
    "Tamil": "Tamil",
}
SET_CODE = re.compile(r"(\d\d)(.+?)(\d|[A-Z])?$")
LANGUAGE_SET = re.compile(r"(L1|L2|FL)([A-Z][a-z]+|InMy)$")
BY_FORM = re.compile(r"(PE|FPW)[A-Z]{2}$")
BAND = re.compile(r"\d\d([P-Y])$")


class NotPrivate(Exception):
    """The importer reads real exports only from data/private/, which git ignores."""


@dataclass
class RealSet:
    code: str
    course_code: str
    grade: int
    group: str  # the export's third part: band (G8), class (G9-10) or grade (IB)
    teacher: str | None  # None until the timetable export gives it (G7)


@dataclass
class RealStudent:
    id: str
    name: str
    grade: int
    programme: str
    pathway: str | None
    residency: str
    mtl_status: str
    home_language: str
    band: str | None
    tutor_group: str | None


@dataclass
class RealSchool:
    sets: list[RealSet]
    students: list[RealStudent]
    enrolments: list[tuple[str, str]]  # (synthetic student id, set code)
    report: dict = field(default_factory=dict)


def private_file(path: Path) -> Path:
    path = path.resolve()
    if not path.is_relative_to(PRIVATE_DIR.resolve()):
        raise NotPrivate(f"{path.name}: real exports are read only from data/private/")
    return path


def course_for(code: str, courses: dict[str, Course]) -> tuple[str | None, str, str]:
    """(course code, kind, token) for a set code. kind: ok | guessed | support | unmapped."""
    m = SET_CODE.match(code)
    assert m, code
    grade, rest = int(m.group(1)), m.group(2)
    token = f"{m.group(1)}{rest}"
    if rest.startswith("Reg"):
        return "REG", "ok", token
    if grade <= 10:
        prefix = "G78" if grade <= 8 else "IG"
        if lang := LANGUAGE_SET.match(rest):
            course, kind = f"{prefix}-{LANG.get(lang.group(2), '?')}-{lang.group(1)}", "ok"
        elif rest in SUPPORT and grade >= 9:
            return SUPPORT[rest], "support", token
        elif form := BY_FORM.match(rest):
            course, kind = ("IG-PEC" if form.group(1) == "PE" else "IG-FPW"), "ok"
        else:
            table = G78 if grade <= 8 else IGCSE
            abbr = table.get(rest) or (GUESSED.get(rest) if grade >= 9 else None)
            kind = "ok" if rest in table else "guessed"
            course = f"{prefix}-{abbr}"
    elif rest == "TOK":
        course, kind = "IB-TOK", "ok"
    else:
        level, subject = rest[0], rest[1:]
        abbr = IB.get(subject) or GUESSED.get(subject)
        kind = "ok" if subject in IB else "guessed"
        course = f"IB-{abbr}-{'HL' if level == 'H' else 'SL'}"
    return (course, kind, token) if course in courses else (None, "unmapped", token)


def _profile(student_courses: list[Course]) -> tuple[str, str, str]:
    """Synthetic residency, MTL status and home language, consistent with the languages."""
    for c in student_courses:
        tiered = not c.code.endswith("-FL") and "AI" not in c.code
        if c.language in MTL_LANGUAGES and tiered:
            return "SC", "MTL", MTL_LANGUAGES[c.language]
        if c.language == "Hindi" and tiered:
            return "SC", "MTL-in-lieu", "Hindi"
    return "International", "Not applicable", "English"


def build_from_class_list(path: Path, courses: dict[str, Course]) -> RealSchool:
    with path.open(newline="", encoding="utf-8-sig") as f:
        rows = [[c for c in r[1:] if c] for r in list(csv.reader(f))[1:]]  # drops SchoolID
    rng = random.Random(SEED)
    rng.shuffle(rows)  # synthetic IDs carry no trace of the real ID order

    kinds: dict[str, Counter] = defaultdict(Counter)
    teachers: dict[str, Counter] = defaultdict(Counter)
    sets: dict[str, RealSet] = {}
    enrolled: list[list[str]] = []
    for cells in rows:
        codes = []
        for cell in cells:
            _, code, group, teacher = cell.split("/")
            course, kind, token = course_for(code, courses)
            if code not in teachers:
                kinds[kind][token] += 1
            teachers[code][teacher] += 1
            if course is None:
                continue
            sets.setdefault(code, RealSet(code, course, int(code[:2]), group, None))
            codes.append(code)
        enrolled.append(codes)
    for code, s in sets.items():
        s.teacher = teachers[code].most_common(1)[0][0]

    # Grade 7 mirrors Grade 8: same sets and enrolment patterns, synthetic students.
    for code in [c for c in sets if c.startswith("08")]:
        g8 = sets[code]
        sets["07" + code[2:]] = RealSet(
            "07" + code[2:], g8.course_code, 7, "07" + g8.group[2:], None
        )
    enrolled += [
        ["07" + c[2:] for c in codes] for codes in enrolled if codes and codes[0][:2] == "08"
    ]

    students, enrolments = [], []
    for n, codes in enumerate(enrolled, start=1):
        sid = f"S{n:04d}"
        grade = sets[codes[0]].grade if codes else 0
        student_courses = [
            courses[sets[c].course_code] for c in codes if sets[c].course_code in courses
        ]
        coordinated = any(c.code == "IG-COS" for c in student_courses)
        programme = (
            "G78"
            if grade <= 8
            else "IBDP"
            if grade >= 11
            else "IGCSE_B"
            if coordinated
            else "IGCSE_A"
        )
        bands = [b.group(1) for c in codes if (b := BAND.match(sets[c].group))]
        regs = sorted(c for c in codes if sets[c].course_code == "REG")
        students.append(
            RealStudent(
                sid,
                f"{rng.choice(FIRST_NAMES)} {rng.choice(SURNAMES)}",
                grade,
                programme,
                ("B" if coordinated else "A") if programme.startswith("IGCSE") else None,
                *_profile(student_courses),
                band=Counter(bands).most_common(1)[0][0] if grade <= 8 and bands else None,
                tutor_group=regs[0] if regs else None,
            )
        )
        enrolments += [(sid, c) for c in codes]

    report = {
        "students": dict(sorted(Counter(s.grade for s in students).items())),
        "sets": dict(sorted(Counter(s.grade for s in sets.values()).items())),
        "enrolments": len(enrolments),
        "teachers": len({s.teacher for s in sets.values() if s.teacher}),
        "guessed": dict(kinds["guessed"]),
        "support": dict(kinds["support"]),
        "unmapped": dict(kinds["unmapped"]),
        "sets_with_several_teachers": sum(len(t) > 1 for t in teachers.values()),
        "students_without_registration": sum(s.tutor_group is None for s in students),
    }
    return RealSchool(list(sets.values()), students, enrolments, report)


def main() -> None:
    courses = build_courses(load_config(settings.config_dir))
    school = build_from_class_list(private_file(PRIVATE_DIR / CLASS_LIST), courses)
    for key, value in school.report.items():
        print(f"{key}: {value}")


if __name__ == "__main__":
    main()
