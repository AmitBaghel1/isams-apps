"""Day 4c: builds the realistic demo school from the real exports in data/private/.

* class_lists.csv (iSAMS): students and their sets, each cell grade/set/group/teacher.
* teacher_timetables.xlsx (TTS): every lesson's period, teacher and room.

Run inside the API container (report only, then load):
    uv run --with openpyxl python -m seed.import_real
    uv run --with openpyxl python -m seed.import_real --load

* Real set codes, courses and teacher initials are kept (owner decision, 5 Dec 2026).
* Real student IDs never leave this module: each student gets a synthetic ID and name.
* Residency, MTL status, home language are not in the export; they're derived from the
  languages a student takes, so they're synthetic but consistent with the enrolments.
* Grade 7 isn't in the class lists; its students mirror Grade 8's (owner: "grade 7 has same
  structure as grade 8"), placed in the real G7 sets from the timetable.
* Room types and capacities aren't exported: a room's type follows what's mostly taught in
  it, and its capacity is the most students it holds at once (at least 28).
"""

import csv
import json
import random
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from app.config import Config, load_config
from app.settings import settings
from seed.generate import DEPARTMENT, SEED, Course, School, build_courses, load_tables, tables
from seed.names import FIRST_NAMES, SURNAMES
from seed.timetabler import DAY_NAMES, period_id

PRIVATE_DIR = settings.config_dir.parent / "data" / "private"
CLASS_LIST = "class_lists.csv"
TIMETABLE = "teacher_timetables.xlsx"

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
    "MalayB": "MALB", "SpaAb": "SPAAI", "JpnAb": "JPNAI", "VietLit": "VIELIT", "Germ": "GERB",
}  # fmt: skip
# Owner, 5 Dec 2026: "use your guesses"; each is listed in the report as guessed.
GUESSED = {
    "EngLC": "ENG", "EngLCS": "ENG", "PhysEd": "PE",  # IGCSE
    "Eng": "ENGB", "Spa": "SPAB", "Kor": "KORLL", "Hindi": "HINB", "Tamil": "TAMB",
    "JpnL": "JPNLIT", "ChiB1": "CHIB",  # IB: the code doesn't say B, Lang & Lit or ab initio
}  # fmt: skip
FC = {
    "Maths": "MAT", "Bio": "SCI", "Chem": "SCI", "Phys": "SCI", "Eng": "ENG", "Global": "GP",
    "Hist": "HIS", "Drama": "DRA", "Art": "ART", "DTech": "DT", "Music": "MUS", "FPW": "WRE",
    "PE": "PE", "CompSci": "CS", "EA": "EAL",
}  # fmt: skip
# Not in the curriculum: unexamined support courses; lesson counts come from the timetable.
SUPPORT = {"CoSkill": "IG-COSKILL", "LCSStudy": "IG-LCSSTUDY"}
# Sets whose course isn't in the curriculum keep their lessons and students on this
# placeholder, so rooms, teachers and students stay busy when they really are.
OTHER = "OTHER"
LANG = {
    "Chi": "CHI", "Fre": "FRE", "Germ": "GER", "Ger": "GER", "Ind": "INM", "Viet": "VIE",
    "Jpn": "JPN", "Jap": "JPN", "Spa": "SPA",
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


def course_for(code: str, courses: dict[str, Course]) -> tuple[str, str, str]:
    """(course code, kind, token) for a set code. kind: ok | guessed | support | unmapped."""
    m = SET_CODE.match(code)
    assert m, code
    grade, rest = int(m.group(1)), m.group(2)
    token = f"{m.group(1)}{rest}"
    if rest.startswith("Reg"):
        return "REG", "ok", token
    if grade <= 10:
        prefix = "G78" if grade <= 8 else "IG"
        if grade == 10 and rest.startswith("FC"):
            prefix, rest = "FC", rest[2:]
        if lang := LANGUAGE_SET.match(rest):
            course, kind = f"{prefix}-{LANG.get(lang.group(2), '?')}-{lang.group(1)}", "ok"
        elif rest in SUPPORT and grade >= 9:
            return SUPPORT[rest], "support", token
        elif prefix == "FC":
            course, kind = f"FC-{FC.get(rest)}", "ok"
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
    return (course, kind, token) if course in courses else (OTHER, "unmapped", token)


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
            sets.setdefault(code, RealSet(code, course, int(code[:2]), group, None))
            codes.append(code)
        enrolled.append(list(dict.fromkeys(codes)))  # a few cells repeat a set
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


# ---------------------------------------------------------------- timetable export

ROOM_TYPE = {
    "Science": "Science Lab",
    "Design & Technology": "D&T",
    "Art": "Art",
    "Music": "Music",
    "Drama": "Drama",
    "Computer Science": "ICT",
    "Physical Education": "Gym",
}
# Lessons the export lists without a room (mostly PE outdoors, some registration groups).
NO_ROOM = "NOROOM"
MIN_ROOM_CAPACITY = 28  # ASSUMPTION: the export has no capacities
# Day 14 demo scenarios on the real school (app/demo.py). teacher01-03 teach scenarios 1-3;
# scenario 8's set is made exactly full, as the synthetic school does with its own.
SCENARIO_LESSONS = [("09ChemU", "A-WED-P5"), ("11HEconR", "A-MON-P1"), ("07L1GerP", "A-FRI-P2")]
SCENARIO_FULL_SET = "10FLChiQ"
SCHOOL_COPY = "realistic_school.json"  # what the demo reset reloads
DAY = re.compile(r"D(\d+)$")
ROOM_BLOCK = re.compile(r"B\d|SH|L|\d")


@dataclass
class Timetable:
    lessons: list[tuple[str, str, str, str]]  # (teacher, period id, set, room)
    joint: set[tuple[str, str]]  # sets taught together in one cell
    skipped: Counter


def read_timetable(rows: list[tuple]) -> Timetable:
    """The TTS "Teacher Timetables" sheet: per teacher a header, then D1-D10 rows whose
    TG and L1-L5 cells hold "set\nroom" pairs. Other columns are duties and are skipped."""
    tt = Timetable([], set(), Counter())
    teacher, columns = None, ()
    for i, row in enumerate(rows):
        first = str(row[0] or "").strip()
        if first.startswith("Teacher Timetable:"):
            teacher, columns = first.split(":", 1)[1].strip(), rows[i + 1]
            continue
        day = DAY.match(first)
        if teacher is None or day is None:
            continue
        d = int(day.group(1))
        week, name = "A" if d <= 5 else "B", DAY_NAMES[(d - 1) % 5]
        for column, cell in zip(columns[1:], row[1:], strict=False):
            if column == "TG":
                period = f"{week}-{name.upper()}-TG"
            elif column in ("L1", "L2", "L3", "L4", "L5"):
                period = period_id(week, name, int(column[1]))
            else:
                continue
            parts = [p.strip() for p in str(cell or "").split("\n") if p.strip()]
            if len(parts) == 1 and SET_CODE.match(parts[0]):
                parts.append(NO_ROOM)
            pairs = [
                (a, b) for a, b in zip(parts[0::2], parts[1::2], strict=False) if SET_CODE.match(a)
            ]
            if not pairs:
                if parts:
                    tt.skipped["no set and room"] += 1
                continue
            if len(parts) % 2:
                tt.skipped["odd line"] += 1
            tt.lessons += [(teacher, period, code, room) for code, room in pairs]
            codes = sorted({code for code, _ in pairs})
            tt.joint |= {(a, b) for a in codes for b in codes if a < b}
    return tt


def _extra_course(code: str, name: str, programmes: list[str], lessons: int) -> Course:
    return Course(code, name, programmes, max(lessons, 1), "STU", code, examined=False)


def school_tables(class_list: Path, timetable_rows: list[tuple], cfg: Config):
    """(tables, demo links, report) for the realistic school, ready for load_tables."""
    courses = build_courses(cfg)
    school = build_from_class_list(class_list, courses)
    tt = read_timetable(timetable_rows)
    report = dict(school.report)
    sets = {s.code: s for s in school.sets}

    lessons: dict[tuple[str, str], tuple[str, str]] = {}
    for teacher, period, code, room in tt.lessons:
        lessons.setdefault((code, period), (teacher, room))  # co-taught: first teacher kept
    report["co_taught_lessons_merged"] = len(tt.lessons) - len(lessons)
    report["cells_skipped"] = dict(tt.skipped)
    taught = {code for code, _ in lessons}

    # Grade 7: the timetable's real G7 sets replace the mirror of Grade 8.
    for code in [c for c in sets if c.startswith("07") and c not in taught]:
        del sets[code]
    extra: Counter = Counter()
    for code in sorted(taught - sets.keys()):
        course, kind, token = course_for(code, courses)
        twin = sets.get("08" + code[2:])
        group = "07" + twin.group[2:] if code.startswith("07") and twin else code[:2]
        sets[code] = RealSet(code, course, int(code[:2]), group, None)
        if kind != "ok":
            extra[f"{kind}: {token}"] += 1
    report["timetable_only_sets"] = dict(extra)
    enrolments = [(sid, c) for sid, c in school.enrolments if c in sets]
    report["g7_enrolments_without_a_real_set"] = len(school.enrolments) - len(enrolments)

    per_set: dict[str, Counter] = defaultdict(Counter)
    rooms_of: dict[str, Counter] = defaultdict(Counter)
    for (code, _), (teacher, room) in lessons.items():
        per_set[code][teacher] += 1
        rooms_of[code][room] += 1
    for code, s in sets.items():
        if per_set[code]:
            s.teacher = per_set[code].most_common(1)[0][0]
    # No lessons and no teacher in either export (some registration groups): nothing to show.
    unstaffed = [code for code, s in sets.items() if not s.teacher]
    for code in unstaffed:
        del sets[code]
    enrolments = [(sid, c) for sid, c in enrolments if c in sets]
    report["sets_without_teacher_or_lessons"] = unstaffed

    count = Counter(code for code, _ in lessons)
    extras = {SUPPORT["CoSkill"]: "Core Skills", SUPPORT["LCSStudy"]: "Learning Support Study"}
    for code, name in extras.items():
        n = max((count[s.code] for s in sets.values() if s.course_code == code), default=1)
        courses[code] = _extra_course(code, name, ["IGCSE_A", "IGCSE_B"], n)
    courses[OTHER] = _extra_course(
        OTHER, "Not in the curriculum", list(cfg.curriculum.programmes), 1
    )

    size = Counter(c for _, c in enrolments)
    in_room: Counter = Counter()
    for (code, period), (_, room) in lessons.items():
        in_room[(room, period)] += size[code]
    capacity = defaultdict(lambda: MIN_ROOM_CAPACITY)
    category: dict[str, Counter] = defaultdict(Counter)
    for (code, period), (_, room) in lessons.items():
        capacity[room] = max(capacity[room], in_room[(room, period)])
        category[room][courses[sets[code].course_code].category] += 1
    room_rows = []
    for room in sorted(category):
        main = category[room].most_common(1)[0][0]
        block = ROOM_BLOCK.match(room)
        room_rows.append(
            (
                room,
                block.group(0) if block else room,
                capacity[room],
                ROOM_TYPE.get(main, "General"),
            )
        )

    taught_by: dict[str, Counter] = defaultdict(Counter)
    can_teach: dict[str, set[str]] = defaultdict(set)
    for (code, _), (teacher, _) in lessons.items():
        course = courses[sets[code].course_code]
        can_teach[teacher].add(course.code)
        if course.code not in ("REG", "IB-TOK", OTHER) and course.subject != "STU":
            taught_by[teacher][DEPARTMENT[course.subject]] += 1
    for s in sets.values():
        can_teach[s.teacher or ""].add(s.course_code)
    can_teach.pop("", None)
    department = {
        t: (taught_by[t].most_common(1)[0][0] if taught_by[t] else "Pastoral") for t in can_teach
    }
    load = Counter(t for t, _ in lessons.values())

    picked: dict[str, str] = {}
    for key in SCENARIO_LESSONS:
        if key in lessons:
            t = lessons[key][0]
            picked.setdefault(t, department[t])
    scenario_teachers = len(picked)
    for t in sorted(load, key=lambda t: (-load[t], t)):
        if t not in picked and department[t] not in list(picked.values())[scenario_teachers:]:
            if len(picked) == 5:
                break
            picked[t] = department[t]
    links = {f"teacher{n:02d}": (t, f"{t} ({d})") for n, (t, d) in enumerate(picked.items(), 1)}

    rows = tables(School(cfg, courses, [], [], [], [], [], {}, {}))
    fee = cfg.languages.home_language_programme.fee_applies
    rows |= {
        "rooms": (["code", "block", "capacity", "type"], room_rows),
        "teachers": (
            rows["teachers"][0],
            [
                (t, t, department[t], sorted(can_teach[t]), None, None, [], False)
                for t in sorted(can_teach)
            ],
        ),
        "blocks": (rows["blocks"][0], []),
        "sets": (
            rows["sets"][0],
            [
                (
                    s.code,
                    s.course_code,
                    s.grade,
                    None,
                    s.teacher,
                    rooms_of[s.code].most_common(1)[0][0] if rooms_of[s.code] else None,
                    cap := size[s.code]
                    if s.code == SCENARIO_FULL_SET
                    else max(size[s.code], MIN_ROOM_CAPACITY),
                    min(8, cap),
                )
                for s in sets.values()
            ],
        ),
        "joint_sets": (
            rows["joint_sets"][0],
            [
                (a, b, "Taught together in the timetable")
                for a, b in sorted(tt.joint)
                if a in sets and b in sets
            ],
        ),
        "lessons": (
            rows["lessons"][0],
            [
                (code, period, t, room)
                for (code, period), (t, room) in lessons.items()
                if code in sets
            ],
        ),
        "students": (
            rows["students"][0],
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
            rows["enrolments"][0],
            [
                (sid, c, courses[sets[c].course_code].home_language and fee, "seed")
                for sid, c in enrolments
            ],
        ),
    }
    report |= {
        "sets": dict(sorted(Counter(s.grade for s in sets.values()).items())),
        "enrolments": len(enrolments),
        "lessons": len(rows["lessons"][1]),
        "teachers": len(rows["teachers"][1]),
        "rooms": len(room_rows),
        "joint_pairs": len(rows["joint_sets"][1]),
    }
    return rows, links, report


def read_xlsx(path: Path) -> list[tuple]:
    import openpyxl  # ty: ignore[import-not-found]  # run with: uv run --with openpyxl

    sheet = openpyxl.load_workbook(path, read_only=True, data_only=True).worksheets[0]
    return list(sheet.iter_rows(values_only=True))


def main() -> None:
    """Prints the load report; with --load, replaces the school in DATABASE_URL."""
    cfg = load_config(settings.config_dir)
    rows = read_xlsx(private_file(PRIVATE_DIR / TIMETABLE))
    tables_, links, report = school_tables(private_file(PRIVATE_DIR / CLASS_LIST), rows, cfg)
    for key, value in report.items():
        print(f"{key}: {value}")
    if "--load" in sys.argv:
        load_tables(tables_, links)
        copy = PRIVATE_DIR / SCHOOL_COPY
        copy.write_text(json.dumps({"tables": tables_, "links": links}), encoding="utf-8")
        print(f"Loaded. Snapshot reset to v1. Reset copy: data/private/{SCHOOL_COPY}")


if __name__ == "__main__":
    main()
