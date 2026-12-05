"""Day 13 evals: 20 plain-English requests against the real Gemini model. On demand only,
never in CI (it needs GEMINI_API_KEY and costs a little each run). Needs the seeded school.

    docker compose run --rm api uv run --no-sync python -m tests.llm_evals.run

Passes at 18 of 20 or better (TICKETS.md, Day 13).
"""

import sys

from app.auth import current_user
from app.config import load_config
from app.llm.parse import ParseFailed, parse
from app.llm.provider import get_provider
from app.settings import settings
from app.state import get_state


def room(user, s, p, r):
    return user, {"type": "room_change", "set": s, "period": p, "room": r}


def move(user, s, p, to, r=None):
    found = {"type": "lesson_move", "set": s, "period": p, "to_period": to}
    return user, found | ({"room": r} if r else {})


def swap(user, a, b):
    return user, {
        "type": "lesson_swap",
        "a": dict(zip(("set", "period"), a, strict=True)),
        "b": dict(zip(("set", "period"), b, strict=True)),
    }


def reassign(user, s, p, t):
    return user, {"type": "reassign", "set": s, "period": p, "teacher": t}


QUESTION = "question"

CASES = [
    (
        "Move my Year 9 chemistry on Monday week B period 2 to L18",
        room("teacher01", "9CHE-1", "B-MON-P2", "L18"),
    ),
    (
        "Can 9CHE-1 on B-MON-P2 go in lab L19 instead?",
        room("teacher01", "9CHE-1", "B-MON-P2", "L19"),
    ),
    (
        "Swap my Year 9 physics on Week A Monday P4 with my Year 9 chemistry on Week A Wed P3",
        swap("teacher01", ("9PHY-5", "A-MON-P4"), ("9CHE-1", "A-WED-P3")),
    ),
    ("Move 9PHY-5 from A-TUE-P4 to A-TUE-P2", move("teacher01", "9PHY-5", "A-TUE-P4", "A-TUE-P2")),
    (
        "Please give my Week B Thursday period 2 chemistry class to T101",
        reassign("teacher01", "9CHE-1", "B-THU-P2", "T101"),
    ),
    (
        "Move my Year 10 science on Wednesday week B P4 to Friday week A period 2, in L19",
        move("teacher01", "10FCSCI-1", "B-WED-P4", "A-FRI-P2", "L19"),
    ),
    ("Move my chemistry", ("teacher01", QUESTION)),
    (
        "I need a different room for my Grade 9 physics on Monday A P4: L20 please",
        room("teacher01", "9PHY-5", "A-MON-P4", "L20"),
    ),
    ("Shift 9CHE-1 B-TUE-P2 into L01", room("teacher01", "9CHE-1", "B-TUE-P2", "L01")),
    (
        "Move my IB chemistry on A-THU-P3 to B-THU-P4",
        move("teacher01", "11CHEHL-3", "A-THU-P3", "B-THU-P4"),
    ),
    (
        "Move 11ECOHL-1 on A-TUE-P5 to A-WED-P4",
        move("teacher02", "11ECOHL-1", "A-TUE-P5", "A-WED-P4"),
    ),
    (
        "Swap my Year 7 history on Tuesday A period 1 with my Year 8 history on Tuesday A period 4",
        swap("teacher02", ("7HIS-4", "A-TUE-P1"), ("8HIS-6", "A-TUE-P4")),
    ),
    (
        "Move my Economics HL on Week B Monday P5 to room 3G01",
        room("teacher02", "11ECOHL-1", "B-MON-P5", "3G01"),
    ),
    (
        "Have T101 take my Week A Friday period 3 Year 8 history",
        reassign("teacher02", "8HIS-6", "A-FRI-P3", "T101"),
    ),
    ("Move my business lesson", ("teacher02", QUESTION)),
    (
        "Swap my Year 7 geography on Tuesday A P3 with my Year 7 history on Tuesday A P5",
        swap("teacher03", ("7GEO-2", "A-TUE-P3"), ("7HIS-2", "A-TUE-P5")),
    ),
    ("Move 7GEO-10 A-WED-P2 to B-FRI-P1", move("teacher03", "7GEO-10", "A-WED-P2", "B-FRI-P1")),
    (
        "Put my week B Tuesday P3 Grade 10 geography in 1G13",
        room("teacher03", "10GEO-3", "B-TUE-P3", "1G13"),
    ),
    ("Move 9CHE-1 B-MON-P2 into L18", room("timetabler", "9CHE-1", "B-MON-P2", "L18")),
    ("Reassign 7HIS-2 B-WED-P5 to T073", reassign("timetabler", "7HIS-2", "B-WED-P5", "T073")),
]


def main() -> int:
    if not settings.gemini_api_key:
        print("GEMINI_API_KEY isn't set: nothing to run")
        return 2
    state, cfg, llm = get_state(), load_config(settings.config_dir), get_provider()
    passed = 0
    for i, (text, (user, expected)) in enumerate(CASES, start=1):
        try:
            found = parse(state, cfg, current_user(user), text, llm)
            got = found["kind"] if expected == QUESTION else found.get("change")
        except (ParseFailed, Exception) as e:  # any failure counts against the model
            got = f"{type(e).__name__}: {e}"
        ok = got == expected
        passed += ok
        print(f"{'ok  ' if ok else 'FAIL'} {i:2} {user:10} {text}")
        if not ok:
            print(f"        expected {expected}\n        got      {got}")
    print(f"\n{passed} of {len(CASES)} parsed correctly (pass mark 18)")
    return 0 if passed >= 18 else 1


if __name__ == "__main__":
    sys.exit(main())
