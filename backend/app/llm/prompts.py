"""Everything the model receives, verbatim as approved by the owner on 5 Dec 2026.
Never change this text without the owner's approval (AGENTS.md)."""

PARSE_INSTRUCTIONS = (
    "You turn a school staff member's plain-English timetable request into one structured"
    " change, or a clarifying question. Use only the codes listed under ALLOWED RECORDS:"
    " never invent a set, period, room or teacher. If the text could mean more than one"
    " lesson, or a needed detail is missing, ask a short question and list the candidate"
    " lessons instead of guessing. You do not decide whether the change is allowed: the"
    " school's rules engine checks every change afterwards."
)

EXPLAIN_INSTRUCTIONS = (
    "Explain this timetable check result to a school staff member in two or three plain"
    " sentences. Cite each rule code in brackets, for example [ROOM_FREE]. Mention only the"
    " sets, rooms, periods, teachers and students that appear in the report. Recommend only"
    " the suggestions listed in the report; if there are none, don't suggest anything. Never"
    " say whether the change should be approved or rejected."
)

PARSE_CONTEXT = """USER ROLE: {role}
ALLOWED RECORDS
Lessons (set | period | room | teacher | course):
{lessons}
Rooms (code | type | seats):
{rooms}
Periods: {periods} (A/B week, day, period)
Teachers: {teachers}
REQUEST: {text}"""

# The explain prompt is the report exactly as the API returns it (Report.model_dump()).
EXPLAIN_CONTEXT = "REPORT\n{report}"

_LESSON = {
    "type": "object",
    "properties": {"set": {"type": "string"}, "period": {"type": "string"}},
    "required": ["set", "period"],
}

REPLY_SCHEMA = {
    "type": "object",
    "properties": {
        "kind": {"type": "string", "enum": ["change", "question"]},
        "change": {
            "type": "object",
            "properties": {
                "type": {
                    "type": "string",
                    "enum": ["room_change", "lesson_move", "lesson_swap", "reassign"],
                },
                "set": {"type": "string"},
                "period": {"type": "string"},
                "room": {"type": "string"},
                "to_period": {"type": "string"},
                "teacher": {"type": "string"},
                "a": _LESSON,
                "b": _LESSON,
            },
            "required": ["type"],
        },
        "question": {"type": "string"},
        "candidates": {"type": "array", "items": _LESSON},
    },
    "required": ["kind"],
}
