"""Day 14: the demo's reset and its nine scenario buttons (BEHAVIOUR.md section 7).

Timetabler only. A scenario button sets up what the scenario needs (scenario 9 submits its
two requests) and returns who to act as, which screen to open and what to click there. The
screens then run the real checks; nothing here decides validity.
"""

import json
from dataclasses import dataclass

from psycopg.types.json import Jsonb

from app.auth import DemoUser, OutOfScope
from app.config import Config
from app.db import connect
from app.settings import settings
from app.state import State, UnknownRecord, get_state
from app.timetable import ChangeRequest, save

SCHOOL_COPY = settings.config_dir.parent / "data" / "private" / "realistic_school.json"


@dataclass(frozen=True)
class Scenario:
    title: str
    user: str  # demo username to act as
    screen: str  # screen slug
    steps: tuple[str, ...]
    expect: str
    requests: tuple[dict, ...] = ()  # changes the button submits as the timetabler
    move_from: str | None = None  # scenario 8: the student comes from this set


IGCSE_STUDENT = "New student: Grade 9, Singapore Citizen, MTL, home language Chinese."
SELECTIONS = {
    4: Scenario(
        "Pathway A student picks Art and Music",
        "igcsecoord",
        "selections",
        (
            IGCSE_STUDENT,
            "Programme IGCSE Pathway A. Additional Language: Chinese (L2).",
            "Options: Art and Music.",
        ),
        "Red: IGCSE_OPT1_HUMANITY (the first option must be a Humanity).",
    ),
    5: Scenario(
        "IB student with no Group 2 subject",
        "ibcoord",
        "selections",
        (
            "New student: Grade 11, International, MTL status Not applicable, home language "
            "English.",
            "Programme IB Diploma. Leave Group 2 empty. Group 1 English Literature SL,",
            "Group 3 Economics HL, Group 4 Physics HL, Group 5 Maths Analysis & Approaches SL,",
            "Group 6 Chemistry HL.",
        ),
        # Rehearsal, 6 Dec 2026: the form has one row per group, so with Group 2 empty only 5
        # subjects fit, and the 5-subject reds come too.
        "Red: IB_GROUPS_1_TO_5 (no Group 2 language). The other reds follow from having 5 "
        "subjects.",
    ),
    6: Scenario(
        "Singapore Citizen whose only language is Spanish",
        "igcsecoord",
        "selections",
        (
            IGCSE_STUDENT,
            "Programme IGCSE Pathway A. Additional Language: Spanish (FL).",
            "Options: Economics and Art.",
        ),
        "Red: LANG_MTL_SCPR (SC and PR students take a Mother Tongue Language).",
    ),
    7: Scenario(
        "New Korean-speaking IB student",
        "ibcoord",
        "placement",
        (
            "New student: Grade 11, International, MTL status Not applicable, home language "
            "Korean.",
            "Programme IB Diploma. Group 1 English Literature SL, Group 2 Korean B SL,",
            "Group 3 Economics HL, Group 4 Chemistry HL, Group 5 Maths Analysis & Approaches SL,",
            "Group 6 Biology HL. Then Find placements.",
        ),
        "Ranked, clash-free set combinations, each with a Korean B set.",
    ),
}


def _school(
    room: tuple[str, str, str, str],
    move: tuple[str, str, str, str],
    swap: tuple[str, str, str, str],
    full: tuple[str, str, str],
    batch: tuple[str, str, str, str],
) -> dict[int, Scenario]:
    lab_set, lab_period, lab, _ = room
    move_set, move_from, move_to, other = move
    a_set, a_period, b_set, b_period = swap
    from_set, full_set, parallel = full
    one, two, batch_period, batch_room = batch
    return {
        1: Scenario(
            "Move Chemistry to a lab that's already booked",
            "teacher01",
            "requests",
            (
                "Type of change: Room change.",
                f"Lesson: {lab_set} at {lab_period}.",
                f"New room: {lab}.",
            ),
            "Red: ROOM_FREE, with 3 free labs suggested.",
        ),
        2: Scenario(
            "Move an IB Economics HL lesson onto students' other lessons",
            "teacher02",
            "requests",
            (
                "Type of change: Move the lesson.",
                f"Lesson: {move_set} at {move_from}.",
                f"Move to period: {move_to}.",
            ),
            f"Red: STUDENTS_FREE, saying how many students have {other} then.",
        ),
        3: Scenario(
            "Swap two of a teacher's lessons",
            "teacher03",
            "requests",
            (
                "Type of change: Swap with another lesson.",
                f"First lesson: {a_set} at {a_period}.",
                f"Second lesson: {b_set} at {b_period}.",
            ),
            "Green: the two lessons trade slots.",
        ),
        **SELECTIONS,
        8: Scenario(
            "Move a student into a full set",
            "igcsecoord",
            "moves",
            (
                "Student: {student}.",
                f"From {from_set} to {full_set}.",
            ),
            f"Red: SEAT_AVAILABLE, with {parallel} suggested.",
            move_from=from_set,
        ),
        9: Scenario(
            "Two room changes that book the same room",
            "timetabler",
            "approvals",
            (
                f"Two requests are waiting: {one} and {two}, both to {batch_room} at "
                f"{batch_period}.",
                "Tick both and check them together.",
            ),
            "Each is green alone; together, red: BATCH_CONFLICT.",
            requests=tuple(
                {"type": "room_change", "set": s, "period": batch_period, "room": batch_room}
                for s in (one, two)
            ),
        ),
    }


# One definition per school. The synthetic school's match tests/test_scenarios.py; the real
# school's were found in its data on 6 Dec 2026 (set and room codes only).
SCHOOLS = {
    "synthetic": _school(
        ("9CHE-1", "B-MON-P2", "L02", ""),
        ("11ECOHL-1", "A-TUE-P5", "A-WED-P4", "Physics HL"),
        ("7GEO-2", "A-TUE-P3", "7HIS-2", "A-TUE-P5"),
        ("9L2CHI-2", "9L2CHI-1", "9L2CHI-3"),
        ("9CHE-1", "8SCI-1", "B-MON-P2", "L18"),
    ),
    "realistic": _school(
        ("09ChemU", "A-WED-P5", "L1", ""),
        ("11HEconR", "A-MON-P1", "A-MON-P5", "Biology HL or Chemistry HL"),
        ("07L1GerP", "A-FRI-P2", "08FLGermP", "A-FRI-P4"),
        ("10FLChiP", "10FLChiQ", "10FLChiR (and the empty 10FLChiS)"),
        ("12SESSP", "12SEnLLW", "A-FRI-P1", "1C1"),
    ),
}


MARKER = {"synthetic": "9CHE-1", "realistic": "09ChemU"}  # each school's scenario 1 set


def school_of(state: State) -> str:
    """Which demo school is loaded."""
    return "realistic" if MARKER["realistic"] in state.sets else "synthetic"


def _timetabler(user: DemoUser) -> None:
    if user.role != "timetabler":
        raise OutOfScope(f"{user.username} can't run the demo controls")


def reset(user: DemoUser) -> dict:
    """Reload the demo school (the realistic one when its copy exists), clear every request
    and put the snapshot back to version 1. The audit log is kept and records the reset."""
    _timetabler(user)
    from seed.generate import build_school, load, load_tables  # slow imports: only here

    if SCHOOL_COPY.exists():
        copy = json.loads(SCHOOL_COPY.read_text(encoding="utf-8"))
        links = {k: tuple(v) for k, v in copy["links"].items()}
        load_tables(copy["tables"], links, keep_audit=True)
        school = "realistic"
    else:
        load(build_school(), keep_audit=True)
        school = "synthetic"
    with connect() as conn:
        conn.execute(
            "insert into audit_log (action, actor, email, after) values ('reset', %s, %s, %s)",
            (user.username, user.email, Jsonb({"school": school, "snapshot_version": 1})),
        )
    return {"school": school, "snapshot_version": 1}


def scenario(cfg: Config, user: DemoUser, n: int) -> dict:
    _timetabler(user)
    state = get_state()
    scenarios = SCHOOLS[school_of(state)]
    if n not in scenarios:
        raise UnknownRecord(f"Unknown scenario: {n}")
    s = scenarios[n]
    made = [
        save(state, cfg, user, ChangeRequest.model_validate({"changes": [c]}))["id"]
        for c in s.requests
    ]
    student = state.students_of_set(s.move_from)[0] if s.move_from else None
    return {
        "n": n,
        "title": s.title,
        "user": s.user,
        "screen": s.screen,
        "steps": [step.replace("{student}", student or "") for step in s.steps],
        "expect": s.expect,
        "requests": made,
        "student": student,
    }
