# How the Timetable Change Checker behaves

This describes what the demo does, screen by screen and rule by rule. [BUILD_PLAN.md](BUILD_PLAN.md) says how and when it gets built. Where the school hasn't confirmed a rule yet, the demo uses an assumption marked **(assumed)**. Every assumption is a value in `config/*.yaml`, so changing it later doesn't need code.

## 1. The one idea

Nothing changes the timetable until the rules engine has checked it. Every room change, lesson move, swap, reassignment, set move, new-student placement and subject choice goes through the same path:

```
request ──► structured change ──► trial copy of the timetable ──► every active rule ──► report
                                     (real data untouched)                                │
                     pass / warn / fail ◄─────────────────────────────────────────────────┘
```

- **Code decides validity.** The FastAPI rules engine is the only thing that says pass or fail. The frontend and the LLM never do.
- **Every result carries evidence.** Each item in a report names its rule code and the records involved: student IDs, set codes, room codes, period IDs.
- **iSAMS stays the master.** The app reads a snapshot, approves changes, and produces an ordered change list for someone to enter in iSAMS. It never writes to iSAMS.
- **Real data, kept local.** The demo runs on the school's real timetable exports, with staff by initials and students by ID only, and no names. The files stay on the dev machine and out of git. A synthetic school (section 3) is used for CI, the tests and as a fallback.

## 2. Who uses it

Login is a **demo role switcher**: a dropdown in the header to pick a dummy user. There's no password. It's a demo mechanism for a localhost demonstration, **not production authentication**. The backend still reads the chosen user on every request and enforces what that role may see and do.

| Role | Demo users | Sees | Can submit | Can approve |
|---|---|---|---|---|
| Timetabler | `timetabler` | Everything | Any request | Timetable changes, set moves, placements |
| IGCSE coordinator | `igcsecoord` | Students and sets in G9–10 (IGCSE + FC) | Subject selections, set moves, placements for their grades | Subject selections for their grades |
| IB coordinator | `ibcoord` | Students and sets in G11–12 | Same, for IB | Subject selections for IB |
| Teacher | `teacher01` … `teacher70` | Their own timetable and requests, plus the names of students in their own sets | Room change, lesson move, swap and reassign for their own lessons | Nothing |

Scope is enforced in the backend, not hidden in the UI. A teacher who asks the API for another teacher's lesson gets `403`.

In the demo, a timetabler or coordinator may approve their own request. The audit log records that they were both submitter and approver.

## 3. The synthetic school (CI, tests and fallback)

`seed/generate.py` builds the same school every time from the config files and a fixed random seed:

- **Students:** 600, 100 per grade from G7 to G12. G10 is split between IGCSE and a 40-student Foundation Course cohort. The residency mix is about 45% SC, 15% PR and 40% International. About 15% have a home language that isn't on the school list.
- **Staff:** 70 teachers and 6 external Home Language tutors. Six teachers are part-timers with blocked days.
- **Rooms:** 50, named after the campus blocks.
- **Timetable:** 50 periods (Week A/B × Mon–Fri × P1–P5). About 220 sets, 3,000 lessons and 5,500 enrolments.
- **Starting state:** the timetable is clash-free and every student has a valid 50-lesson programme. IB sets are about 85% full, so placement has seats to find.
- **Duties:** not modelled. `TEACHER_FREE` checks lessons only.

The seeded school is **snapshot version 1**. Every approved change bumps the version.

## 4. The validation report

Every check returns the same report shape, whichever screen asked:

```json
{
  "status": "fail",
  "snapshot_version": 41,
  "violations": [
    {
      "rule": "STUDENTS_FREE",
      "severity": "hard",
      "message": "4 students in 11ECOHL-1 have Physics HL in Week A Thu P3.",
      "entities": ["S0412", "S0419", "S0433", "S0457", "11PHYHL-1", "A-THU-P3"]
    }
  ],
  "suggestions": [
    { "kind": "free_period", "period": "A-FRI-P2", "passes": true }
  ]
}
```

| Status | Meaning | Colour | Can submit? | Can approve? |
|---|---|---|---|---|
| `pass` | No violations (info items allowed) | Green | Yes | Yes |
| `warn` | Soft violations only | Amber | Yes | Only with an override reason |
| `fail` | At least one hard violation | Red | Yes, so the approver can see it | No |

- **Info** items, like the Home Language fee badge, never change the status.
- **Suggestions** come from the engine, not the LLM. Examples are free rooms of the right type, free periods where the whole set is free, and parallel sets with seats. Each suggestion has already been checked.
- **Every screen validates live.** Each change is sent to a matching `/validate` endpoint that saves nothing, so the report updates as the user edits.

## 5. Module behaviour

### 5.1 Subject selection checker (coordinators)

1. The coordinator picks a grade and a student, or starts a **hypothetical student** by entering grade, residency, MTL status and home language.
2. The screen shows the programme's slots from `config/curriculum_2027.yaml`:
   - G7–8: language
   - IGCSE: pathway, then options 1–2 (or 1–3) and the Additional Language
   - FC: Arts subject and Additional Language
   - IB: Groups 1–6 with HL/SL
3. Each dropdown offers only courses that have a set this year. Courses with no set appear greyed out with the rule `SEL_COURSE_RUNS`.
4. As each slot is filled, the rules light up next to it:
   - **Selection rules:** `IGCSE_OPT1_HUMANITY`, `IB_GROUPS_1_TO_5` and the others.
   - **Language rules:** `LANG_MTL_SCPR` and `LANG_HOME_ELIGIBLE`.
   - **Lesson total:** a running total out of 50.
5. **Home Language** choices show an "additional fees apply" badge (`LANG_FEE_FLAG`, info). FC students who are SC/PR show an "Additional Language exam required" note (`FC_SCPR_LANG_EXAM`, info).
6. **IB rules:**
   - Taking 4 HL is a soft violation (`IB_HL_SL_SPLIT`), which a coordinator can override with a reason.
   - The other 11 lessons are a fixed IB core block **(assumed: TOK 4, PE 2, study 5)**, so IB students also total 50.
7. The coordinator saves the selection as a request. The coordinator for that grade approves it, and the approved selection is stored against the student.
8. **Getting the student into sets:** if the approved selection differs from the student's current sets, the screen offers **Find sets**. This runs the placement search (5.3) for the changed courses and creates a set-move request for the timetabler. A selection on its own never changes a timetable.

Hypothetical students can be checked but not saved.

### 5.2 Student set moves (timetabler, coordinators)

1. Search for a student. The screen shows their sets and their personal timetable.
2. Pick one set, then a target set. Targets are parallel sets of the same course and level by default. A different course is allowed if the resulting combination passes the selection rules (`MOVE_SAME_COURSE`).
3. The live report checks:
   - **Hard:** a seat is free in the target set (`SEAT_AVAILABLE`), and the target set's lessons don't clash with any of the student's other sets (`MOVE_NO_CLASH`).
   - **Soft:** the source set stays at or above its minimum size (`SET_MIN_SIZE`), and parallel sets stay balanced (`SET_BALANCE`).
4. If the target set is full, the report suggests the parallel set with seats (scenario 8).
5. **Language moves** are the common case. All language sets, including Home Language tutor groups, share one block, so a language move only needs a seat check and the clash search is skipped.
6. Submit, and the timetabler approves.

### 5.3 New-student placement (timetabler, coordinators)

1. Enter the new student's grade, residency, MTL status and home language, plus the required courses. The required courses can come from a selection checked in 5.1.
2. The search lists every combination of sets that:
   - covers every required course,
   - has a seat in each set,
   - gives the student no clashes,
   - passes the language rules.
3. Results are ranked:
   1. Fewest soft violations
   2. Best set balance: prefer the emptier parallel set
   3. Fewest Home Language tutor bookings needed
4. The screen shows the top 10, each with its full timetable preview and report.
5. **Home Languages:**
   - A Home Language course is valid when the student is eligible (`LANG_HOME_ELIGIBLE`) and a tutor and room are free in the language block.
   - For IB, it can fill Group 1 or Group 2, but the same language can't fill both (`IB_SAME_LANG_TWICE`).
   - Scenario 7 is the Korean-speaking IB student.
6. Pick one combination, and it becomes a `new_student` request with the proposed enrolments for the timetabler to approve.

### 5.4 Timetable change requests (teachers)

1. A teacher opens their own timetable with Week A/B tabs and picks one or two lessons.
2. They choose a request type:

   | Request type | What the teacher picks |
   |---|---|
   | Room change | A new room |
   | Lesson move | A new period |
   | Lesson swap | Two of their own lessons, which trade periods |
   | Reassign | A different teacher for the lesson. This is usually requested by the timetabler. |

3. The live report runs these rules:

   | Area | Hard | Soft |
   |---|---|---|
   | Room | `ROOM_FREE`, `ROOM_CAPACITY` | `ROOM_TYPE` |
   | Teacher | `TEACHER_FREE`, `TEACHER_QUALIFIED` | `TEACHER_LOAD` |
   | Students | `STUDENTS_FREE` | |
   | Set | `LESSON_COUNT_KEPT` | `SAME_DAY_LIMIT` |
   | Swap | `SWAP_ATOMIC` | |

   - `SWAP_ATOMIC` means both halves of a swap are checked as one change, so a swap that only works once both halves move still passes.
   - `ROOM_TYPE` is hard for Science, D&T, Art, Music, Drama, ICT and PE, and soft for other courses **(assumed)**.
4. The report names the problem and offers fixes:
   - **Room clash:** offers free rooms of the right type (scenario 1).
   - **Student clash:** names the students who aren't free and offers periods where the whole set is free (scenario 2).
5. Submit, and the request joins the timetabler's queue.

### 5.5 Plain-English requests (everyone, within their own scope)

Every request screen has a text box. Some examples:

- *"Move my Thursday P3 Chemistry to Friday P2."*
- *"Swap my Monday A P1 and P4."*
- *"Move Aiden Tan from Economics HL set 1 to set 2."*
- *"Find sets for a new G11 Korean speaker taking Biology HL, Maths AA SL…"*

How it works:

1. The LLM receives the text and a short list of what the user may touch: their own lessons, or the students and sets their role covers.
2. It returns a **structured change** as JSON that matches a schema. The JSON is validated with Pydantic, with one retry if it doesn't match.
3. Code then resolves every ID. Any ID outside the user's scope is rejected in code, whatever the LLM returned.
4. If the text is ambiguous, for example two Thursday P3 lessons, the LLM returns a clarifying question with the candidate records. It doesn't guess.
5. The parsed change is shown **filled into the normal form** for the user to check. Nothing is validated or submitted until the user confirms the form.
6. If parsing fails twice, the screen says so and leaves the form for the user to fill in by hand.

Every report also has an **Explain** button:

- The LLM receives only the report and writes two or three plain sentences, citing the rule codes and records.
- It may recommend only options from the engine's `suggestions`. It never invents a room, period or set.

The provider is **Gemini**, and the exact model is chosen on day 13. All LLM calls go through one provider-independent interface, `backend/app/llm/`, and the API key stays in the backend. Gemini never decides validity, approves or rejects, or writes to the database.

### 5.6 Approval queue (timetabler; coordinators for selections)

1. **The list** shows every submitted request with its type, requester, age, status colour and the snapshot version it was checked against. It can be filtered by type and status.
   - The timetabler sees everything except subject selections.
   - Coordinators see subject selections for their grades.
2. **Stale check:** if the timetable has moved on since a request was checked (checked at v41, now at v43), the queue re-checks it automatically. Any change in status is shown, for example "was green, now red: ROOM_FREE".
3. **Batch check:** select several requests and click **Check together**. They're applied in order to one trial copy, and any conflict between them is reported as `BATCH_CONFLICT` with both request IDs. This catches two room changes that each pass alone but book the same room (scenario 9).
4. **The decision:**

   | Action | What has to be true | What happens |
   |---|---|---|
   | Approve | Green | Applied straight away |
   | Approve with override | Amber, plus an override reason for each soft rule | Applied straight away |
   | Reject | Always available; a reason is required | Request closes |
   | Approve | Red | Blocked: can't approve |

5. **Applying** a change:
   1. Re-checks against the current snapshot.
   2. Applies the change in one database transaction.
   3. Writes the before and after JSON to `audit_log`, with the actor and any override reason.
   4. Bumps the snapshot version.
   5. Adds the change to the **change list**.
6. Approving a batch applies the requests one at a time, re-checking each against the state left by the one before.

### 5.7 Change list and iSAMS hand-off

- **Change list:** the approved changes not yet entered in iSAMS, in the order to apply them, with the exact field values to type. It downloads as `GET /export/changes.csv`, a stub format until the real iSAMS import format is known.
- **Mark as applied:** once a change is entered in iSAMS, the timetabler marks it `applied`.

Request lifecycle: `draft → submitted → approved | rejected`, then `approved → applied`, which means applied in iSAMS.

**Not in the demo:** re-importing an iSAMS export and diffing it against what was expected. This is step 6 of the post-demo data flow.

### 5.8 Timetable viewer and seat board (everyone, within scope)

- **Timetable viewer:** a grid for a teacher, room, set or student, with Week A/B tabs.
  - Approved changes not yet applied in iSAMS are outlined.
  - The proposal being edited is highlighted.
  - Student timetables are never stored. They're built from enrolments, sets and lessons each time.
- **Seat board:** every IGCSE and IB set with a filled/capacity bar, filtered by block and course. Sets below minimum size or over the balance tolerance are flagged.

### 5.9 Dashboard and demo controls

- **Dashboard:** open requests by status, recent approvals, a seat summary, and the current snapshot version.
- **Run scenario:** one button for each of the 9 named scenarios. Each button sets up the scenario's request and opens it on the right screen with the report showing.
- **Reset demo:** restores snapshot version 1 and clears all requests. This is for rehearsals and between audiences.

## 6. Rules: what's assumed for the demo

These are all in `config/rules.yaml` or `config/curriculum_2027.yaml`. Each can be switched on or off and given a severity.

> **These are assumptions, not confirmed school policy.** They're placeholders so the demo can run, and they must be confirmed before real data is used.

| Topic | Demo assumption | Needs confirming by |
|---|---|---|
| IB lessons beyond the 6 subjects | Fixed core block: TOK 4, PE 2, study 5 | IB coordinator |
| 4 HL | Allowed as a soft violation with override | IB coordinator |
| IB Group 1 SL split | Same split as HL: Literature for English and Indonesian, Language & Literature for the rest | IB coordinator |
| IGCSE Additional Maths | Not in the demo | IGCSE coordinator |
| Home Language lessons | Always in the language block, with an external tutor and a room | Timetabler |
| MTL-in-lieu | Hindi is the only seeded MTL-in-lieu; the approval is a flag on the student | Admissions |
| Set sizes | Minimum 8, maximum = room capacity (18–28), parallel sets within 4 of each other | Timetabler |
| Specialist rooms | Hard for Science, D&T, Art, Music, Drama, ICT and PE; soft otherwise | Timetabler |
| Teacher load | Maximum 5 per day and 40 per cycle; part-timers blocked on their days off | Timetabler |
| Duties | Not modelled | Timetabler |

The full rule list, with codes and severities, is in the blueprint and is copied into `config/rules.yaml` at milestone 1.

## 7. The nine demo scenarios

| # | Scenario | Screen | Expected result |
|---|---|---|---|
| 1 | Move Chemistry 9A to a lab already booked | Change request | Red: `ROOM_FREE`, with 3 free labs suggested |
| 2 | Move an IB Economics HL lesson to a period where 4 of its students have Physics | Change request | Red: `STUDENTS_FREE`, naming the 4 students |
| 3 | Swap two of a teacher's lessons | Change request | Green |
| 4 | Pathway A student picks Art + Music | Subject selection | Red: `IGCSE_OPT1_HUMANITY` |
| 5 | IB student with no Group 2 subject | Subject selection | Red: `IB_GROUPS_1_TO_5` |
| 6 | SC student whose only language is Spanish | Subject selection | Red: `LANG_MTL_SCPR` |
| 7 | New Korean-speaking IB student | Placement | Ranked clash-free options using Korean as a Home Language in Group 1 or 2 |
| 8 | Move a student into a full set | Set moves | Red: `SEAT_AVAILABLE`, with the parallel set suggested |
| 9 | Two room changes that pass alone but book the same room | Approval queue | Each is green alone; checked together, red: `BATCH_CONFLICT` |

Each scenario is also an automated test that must return exactly that result.
