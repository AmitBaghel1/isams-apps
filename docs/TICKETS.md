# Tickets: 14 working days

One ticket per day, worked one at a time. Commits go directly to `main`, with no pull requests. See AGENTS.md for the full workflow. Each ticket goes through these steps:

1. **Planned.** Claude explains the implementation, its dependencies and assumptions, and any decision you need to make. It waits if a business or curriculum decision is needed.
2. **Built.** The acceptance criteria pass.
3. **Checked.** Tests, linting and type checks are run.
4. **Shown working.** The ticket is shown working through the UI or API on seeded data, and the actual results are reported.
5. **Reviewed.** You review it before the next ticket starts.

**Status:** Days 1–4 are completed and tested. Day 4 is awaiting your review. Every other ticket is not started.

**The plan and the behaviour:** [BUILD_PLAN.md](BUILD_PLAN.md) covers the plan. [BEHAVIOUR.md](BEHAVIOUR.md) covers how each module behaves. Rule codes are the blueprint's codes.

| Day | Ticket | Scenarios |
|---|---|---|
| 1 | [Skeleton: monorepo, API, web shell, local Supabase, CI](#day-1-skeleton) | — |
| 2 | [Demo users, role switcher, scope enforcement](#day-2-demo-users-and-role-switcher) | — |
| 3 | [Curriculum config and loader](#day-3-curriculum-config) | — |
| 4 | [Seed generator and greedy timetabler](#day-4-seed-generator) | — |
| 4b | [Model changes for the real school structure](#day-4b-real-structure) | — |
| 4c | [Import the real timetable exports](#day-4c-real-data-import) | — |
| 5 | [Engine core and language rules](#day-5-engine-core) | 6 |
| 6 | [IGCSE, FC and IB selection rules](#day-6-selection-rules) | 4, 5 |
| 7 | [Subject selection screen](#day-7-subject-selection-screen) | 4, 5, 6 |
| 8 | [Set moves and seat board](#day-8-set-moves-and-seat-board) | 8 |
| 9 | [New-student placement](#day-9-placement) | 7 |
| 10 | [Timetable change rules](#day-10-timetable-change-rules) | 1, 2, 3 |
| 11 | [Timetable viewer and change request form](#day-11-viewer-and-request-form) | 1, 2, 3 |
| 12 | [Approval workflow, audit, change list](#day-12-approval-workflow) | 9 |
| 13 | [Plain-English requests and Explain](#day-13-llm) | — |
| 14 | [Dashboard, scenarios, reset, rehearsal](#day-14-demo-polish) | All |

**If the schedule slips, cut in this order:**

1. The Explain button (day 13).
2. Plain-English requests for set moves and placement (day 13).
3. `TEACHER_LOAD` and `SET_BALANCE`.
4. Find sets from a selection (day 9).
5. The CSV export (day 12).

---

## Day 1: Skeleton

**Goal:** the three parts of the app start locally and talk to each other, and CI checks every push.

**Scope:**
- **Backend** (`backend/`):
  - A `uv` project on Python 3.12, with FastAPI and uvicorn.
  - `app/main.py` with `GET /health`. It returns `{"status": "ok", "db": "ok" | "down", "snapshot_version": <int> | null}`.
  - `app/db.py` reads `DATABASE_URL` from the environment.
  - Dev tools: `pytest`, `ruff` and `ty`.
- **Database** (`supabase/`):
  - `supabase init`.
  - Migration `0001_schema.sql` with every table from BUILD_PLAN.md §3. That's the blueprint tables without `duties`, plus `snapshot`, `student_selections`, `demo_users` and `change_list`.
  - Each table has its primary keys, foreign keys and check constraints for enum-like columns.
  - The `snapshot` row starts at version 1.
- **Frontend** (`frontend/`):
  - Next.js App Router with TypeScript, Tailwind and shadcn/ui initialised.
  - A shell layout with a header, a nav listing the 8 screens as placeholders, and a status badge that calls `/health`.
- **Environment:**
  - `.env.example` files for the backend and frontend.
  - Local CORS from `localhost:3000` to `localhost:8000`.
- **CI:** `.github/workflows/ci.yml` runs `ruff check`, `ty check` and `pytest` for the backend, and `npm run lint` and `npm run build` for the frontend, on every push and pull request.
- **README:** how to start Supabase, the API and the web app locally.

**Acceptance:**
- `supabase start` and `supabase db reset` apply the migration with no errors, and every table exists.
- `uv run uvicorn app.main:app` serves `/health` with `db: ok` and `snapshot_version: 1`.
- `npm run dev` shows the shell, and the badge reads "API ok · DB ok · v1". With the API stopped, it reads "API down".
- `pytest` passes, including a `/health` test. `ruff check` and `ty check` report no issues.
- `npm run build` passes.

**Out of scope:** auth, seed data, any screen content.

**Status:** completed and tested.

## Day 2: Demo users and role switcher

**Goal:** every request knows who is asking, and the backend enforces what they may see.

**Scope:**
- **Demo users:** seed the `demo_users` table with `timetabler`, `igcsecoord`, `ibcoord` and `teacher01` to `teacher05`. Teachers link to the teacher records arriving on day 4, so for now the link is a nullable column.
- **Auth:**
  - `app/auth.py` reads an `X-Demo-User` header and resolves it to a user with a role and scope.
  - An unknown or missing user returns `401`.
  - A custom `OutOfScope` exception maps to `403`.
- **Endpoints:**
  - `GET /demo/users` lists the users for the switcher.
  - `GET /me` returns the current user and their scope.
- **Frontend:**
  - A role switcher dropdown in the header, remembered in local storage.
  - `lib/api.ts` sends the header on every call.
  - The nav shows only the screens the role may open.

**Acceptance:**
- Switching user changes the nav.
- Calling `/me` with no header returns `401`.
- Tests cover each role's scope and the `OutOfScope` error.

**Status:** completed and tested. Demo users are in a migration (`..._demo_users.sql`), not `seed.sql`, so CI's database has them too. Which screens each role sees in the nav follows BEHAVIOUR.md §2.

## Day 3: Curriculum config

**Goal:** the 2027 prospectus is data, loaded and validated at startup.

**Scope:**
- **Config files:**
  - `config/curriculum_2027.yaml`: programmes G78, IGCSE_A, IGCSE_B, FC and IBDP. Each has its slots, components, lesson counts and option rules. It includes the IB core block (TOK 4, PE 2, study 5) **(assumed)**.
  - `config/ib_groups.yaml`: the six groups, the HL and SL offers, ESS counting for groups 3 and 4, and ab initio as SL only.
  - `config/languages.yaml`: the MTL list (Chinese, Malay, Tamil), the MTL-in-lieu list (Hindi **(assumed)**), the school languages, and the home languages.
  - `config/rules.yaml`: every rule code with on/off, severity and thresholds. The thresholds are set sizes, room types and teacher load, all **(assumed)**.
- **Loader:**
  - `app/config.py` loads the files into Pydantic models.
  - It fails fast with a clear error naming the file and key.
- **Endpoint:** `GET /curriculum/{programme}`.

**Acceptance:**
- A test proves every programme totals 50 lessons.
- A test proves a malformed YAML file fails with a readable error.
- **You check every YAML file against the prospectus and approve it.** Agents don't edit config after this without your approval.

**Status:** completed and tested, awaiting your review. The 10 assumptions you approved on 29 Nov 2026 are marked `ASSUMPTION` in the YAML. The prospectus check is still to do.

## Day 4: Seed generator

**Goal:** the same valid demo school every time.

**Scope:**
- **`seed/generate.py`,** run with a fixed random seed. It writes CSVs to `seed/output/` and loads them into Supabase.
  - 600 students: 100 per grade, with the FC cohort of 40 in G10.
  - About 45% SC, 15% PR and 40% International, and about 15% with an unlisted home language.
  - 70 teachers (6 of them part-time) and 6 Home Language tutors.
  - 50 rooms and 50 periods.
  - About 220 sets, built from the curriculum blocks.
  - Enrolments giving each student a valid combination. IB sets are filled to about 85%.
- **`seed/timetabler.py`:** the greedy block timetabler. Every set in a block shares that block's periods, and teachers and rooms are assigned without clashes.
- **Record IDs:**
  - Students: `S0001`
  - Teachers: `T001`
  - Tutors: `HT01`
  - Sets: `11ECOHL-1`
  - Periods: `A-THU-P3`
  - Requests: `R0001`
- **Demo users:** teacher demo users are linked to real teacher records.
- **Migration:** a new migration tightens `demo_users` so every `teacher` row must have a `teacher_code`. Day 1 only blocks non-teachers from having one, because teachers don't exist until today.
- **Commands:** `uv run python -m seed.generate` reloads everything and resets the snapshot to version 1.

**Acceptance:**
- Two runs produce identical output.
- Tests prove there are no room, teacher or student clashes, and that every student totals 50 lessons.
- Every set has at least one lesson.

**Status:** completed and tested, awaiting your review.

How the built school differs from the plan:

- **Code location:** `backend/seed/`, so it runs in the API container.
- **Size:** 94 teachers rather than about 70; the timetabler needs that slack at its busiest periods. 333 sets and 1,715 lessons.
- **Rooms per set:** a set can move between rooms. 159 of the 333 sets use more than one room; every lesson's room is still the right type and size.
- **IB study periods:** one study hall per grade in a 100-seat library, instead of one per class.
- **IGCSE option blocks have menus:**
  - O1: the Humanities.
  - O2: Art, Drama, Music, PE, CS and D&T.
  - S3, for Pathway B only: Economics, Geography, History and CS.
- **IB blocks have menus:**
  - HL1: Group 1.
  - HL2: Group 3.
  - HL3: Group 4.
  - SL1: Group 2.
  - SL2: Group 5.
  - SL3: Group 6, or a second Group 3 or 4 subject.

  So no student takes Maths at HL.
- **Home Language tutors:** each takes at most 16 lessons and one block per cohort. Students beyond that take a school language.
- **Teacher demo users:** linked to the teachers of 9CHE-1, 11ECOHL-1, 9MAT-1 and 9ENG-1, plus a part-time PE teacher.

## Day 4b: Real structure

**Goal:** model the real school's structure, and rebuild the synthetic school to match it at the real size.

**Plan:** [drafts/day-4b-proposal.md](drafts/day-4b-proposal.md). You approved it as drafted on 30 Nov 2026.

**Scope:**
- **Config:** language tiers (provisional), EAL, G7–8 banding, Core Skills as a support course, the new IB courses, and two new rules: `EAL_REPLACES` and `BAND_INTACT`.
- **Schema:** a registration period (TG), `students.band`, `joint_sets`, and `sets.block_count`. The database's guard against double-booking is replaced by checks that know about joint sets.
- **Synthetic school:**
  - About 1,360 students: G7 has 200 in 8 forms, G8 has 235 in 10, and G9–12 are at real size.
  - 120 rooms and about 200 staff.
  - G7–8 use 2 blocks × 5 bands, with mixed forms, a language block (block sets plus cross-block H sets) and EAL.
  - G9–10 block English with EAL.
  - IB has 6 subject blocks where HL and SL share lessons, 3 HL-extension blocks, and whole-grade study and PE.
  - Every form gets a tutor and room for TG.

**Status:** completed and tested, awaiting your review.

## Day 4c: Real data import

**Goal:** load the school's real timetable into the same tables the synthetic seed fills, without names, and without the data leaving the machine.

**Waiting on:** the full exports from the owner, as CSV, in `data/private/`:

| Export | Columns |
|---|---|
| Timetable | set, day/period (D1–D10 × L1–L5), teacher initials, room |
| Staff | initials, department |
| Rooms | code, type, capacity (if available) |
| Enrolments | student ID, set |
| Students | student ID, grade, reg group, band, plus residency and MTL status if available |

**Scope:**
- **Importer** (`backend/seed/import_real.py`): reads the exports, maps them onto the schema, and loads them in one transaction. It resets the snapshot to v1, as the seed does.
  - It drops every name column.
  - It refuses to run on files outside `data/private/`.
- **Real structure:** bands P–Y in two blocks, language sets that cut across bands (L1, L2, FL, and the H cross-block sets), EAL in place of English and History, and registration groups.
  - Mapping language tiers onto rules means changes to the protected `config/languages.yaml`. Those need the owner's approval first.
- **Report:** a summary of what was loaded, and what couldn't be mapped (unknown rooms, sets with no course, students with no enrolments). It contains no names.

**Acceptance:**
- **A clean load:** the importer runs on the owner's files, and the app shows real set codes, rooms and teacher initials.
- **No names:** a check confirms the database holds no name column from the source files.
- **Nothing in git:** `git status` shows nothing from `data/private/`.
- **Synthetic tests still pass:** CI keeps running on the synthetic seed.

**Status:** built and loaded into local and cloud Supabase (5 Dec 2026), awaiting your review. Decisions made on 5 Dec 2026:
- **The demo school mirrors the real one:** real set codes, courses, lessons, rooms and teacher initials. Students get synthetic IDs and names. Residency, MTL status and home language are synthetic, derived from the languages each student takes. Pathway is B for students in Co-ordinated Sciences sets, otherwise A.
- **Grade 7:** its students mirror Grade 8's enrolment patterns and are placed in the real Grade 7 sets from the timetable.
- **Codes whose course isn't obvious use the suggested mapping,** each listed as guessed in the report.
- **Cloud too:** the realistic school may also go to the cloud Supabase project (AGENTS.md data rule updated).
- **How it works:** `backend/seed/import_real.py` reads `class_lists.csv` (iSAMS) and `teacher_timetables.xlsx` (TTS, the 19 Nov 2027 export). Only the TG and L1–L5 cells become lessons; duties are skipped. Sets that share a cell are recorded as joint sets.
- **Assumptions (the exports don't have these):**
  - A room's type follows what's mostly taught in it.
  - A room's capacity is the most students it holds at once, and at least 28.
  - Teachers get the default load limits, and their department is the one they teach most.
- **The load:** 1,409 students (235 Grade 7), 877 sets, 4,674 lessons, 14,478 enrolments, 150 teachers, 97 rooms and 24 joint pairs. The class list repeats a set once per timetable block, so repeated cells count once.
- **Config added for the real sets (approved 6 Dec 2026):**
  - IB English Language & Literature now also runs at SL;
  - new IB courses: Japanese ab initio, and German B SL (German B is a guess from the code "SGerm");
  - new language tiers: Indonesian/Malay L1, German L1 and Vietnamese L1;
  - Foundation Course EAL (8 lessons), an ASSUMPTION that it replaces English, as in IGCSE.

  Every real set now has a curriculum course. The synthetic school keeps the choices its scenarios were built on, so these courses get no synthetic students.
- **Dropped:**
  - 4 Grade 9 registration groups with no teacher and no lessons in either export;
  - 307 mirrored Grade 7 enrolments whose set has no real Grade 7 equivalent.
- **The tests use the synthetic school,** so run `seed.generate` before the checks. The Day 14 scenarios are written against the synthetic school, so they need real sets before they can run on this one.

## Day 5: Engine core

**Goal:** the engine can check any change and return the standard report.

**Scope:**
- **`app/state.py`:**
  - `State` loaded from the database: lessons, sets, enrolments, students, rooms and teachers.
  - Derived lookups: student timetable, room booking, teacher booking.
  - `apply(change) -> State` returns a copy.
- **`app/rules/base.py`:**
  - The `Violation`, `Report` and `Suggestion` types.
  - A rule registry keyed by code and request type.
  - Severity and on/off read from `rules.yaml`.
- **`app/engine.py`:** `validate(state, changes) -> Report`, with the pass, warn and fail status from BEHAVIOUR.md §4.
- **Rules:**
  - `SEL_TOTAL_50`
  - `SEL_ONE_LANGUAGE`
  - `SEL_COURSE_RUNS`
  - `LANG_MTL_SCPR`
  - `LANG_HOME_ELIGIBLE`
  - `LANG_FEE_FLAG`
  - `FC_ONE_ART`
  - `FC_SCPR_LANG_EXAM`
- **Endpoint:** `POST /selections/validate`.
- **Method:** built test-first, with a pass and a fail fixture for each rule.

**Acceptance:**
- Scenario 6 (an SC student with only Spanish) returns `LANG_MTL_SCPR`, hard.
- `apply` never changes the original State.

**Status:** completed and tested, awaiting your review. Decisions made on 1 Dec 2026:
- `EAL_REPLACES` was brought forward to this ticket.
- The combined Indonesian/Malay set counts as Malay for `LANG_MTL_SCPR` (provisional).
- The selection request shape was approved.
- Rule messages are written as the rules are built.

The migration `…_course_language.sql` adds `courses.language`.

## Day 6: Selection rules

**Goal:** every IGCSE and IB combination rule is in code.

**Scope:**
- **IGCSE rules** (`selection_igcse.py`):
  - `IGCSE_PATHWAY_SCIENCE`
  - `IGCSE_OPTION_COUNT`
  - `IGCSE_OPT1_HUMANITY`
  - `IGCSE_OPT_ALLOWED`
  - `IGCSE_NO_DUPLICATE`
- **IB rules** (`selection_ib.py`):
  - `IB_SIX_SUBJECTS`
  - `IB_HL_SL_SPLIT`: 4 HL is soft.
  - `IB_GROUPS_1_TO_5`: ESS can count for group 3 or 4.
  - `IB_SIXTH_SUBJECT`
  - `IB_LEVEL_OFFERED`
  - `IB_AB_INITIO_PRIOR`: soft.
  - `IB_SAME_LANG_TWICE`
- **Scenario tests:** `tests/test_scenarios.py` starts here, with scenarios 4, 5 and 6.

**Acceptance:**
- Each rule has its pass and fail tests.
- Scenario 4 returns `IGCSE_OPT1_HUMANITY`, and scenario 5 returns `IB_GROUPS_1_TO_5`.
- A valid seeded student of each programme returns pass.

**Status:** completed and tested, awaiting your review. Decisions made on 1 Dec 2026:
- `IGCSE_OPT1_HUMANITY` means at least one option is a Humanity, in any order.
- IB choices are a list of course codes, with the level in each code.
- 3 HL + 2 SL stays a hard fail until the Day 4c real import.
- `IGCSE_PATHWAY_SCIENCE` flags only sciences from the other pathway.

Assumption: a 4th HL's 3 extra lessons replace study periods, so 4 HL + 2 SL still totals 50.

Open: the config offers English A Lang & Lit at HL only, but the real data is mostly SL.

## Day 7: Subject selection screen

**Goal:** coordinators check and approve subject choices on screen.

**Scope:**
- **Student picker:** search by name or ID, or start a hypothetical student.
- **Slot-by-slot form:** driven by `GET /curriculum/{programme}`. Courses with no set are greyed out.
- **Live report:** calls `/selections/validate` on every change. It shows each rule next to its slot, a running lesson total, the fee badge and the exam note.
- **Save and approve:**
  - `POST /selections` saves a `subject_selection` request.
  - `POST /selections/{id}/approve` stores the selection in `student_selections`. It's limited to the coordinator for that grade, and the timetabler approves for G7–8.
  - Hypothetical students can be checked but not saved.

**Acceptance:**
- You run scenarios 4, 5 and 6 on screen and see the expected rule.
- A valid selection saves and approves.
- A teacher can't open the screen.

**Status:** completed and tested, awaiting your review. Decisions made on 2 Dec 2026:
- The form is driven by `GET /selections/options/{programme}`, not `/curriculum`. There are new endpoints for student search, the pre-fill and the options.
- The report carries `total_lessons`, worked out by the backend.
- Approving records the choices only. It changes no enrolment and doesn't bump the snapshot version.
- The approver is the coordinator for the grade; the timetabler approves only for G7–8.
- An existing student's form is pre-filled from their enrolments.

On screen:
- Rules that name particular subjects appear under their slot. Whole-selection rules (the lesson total, six subjects, the HL/SL split) appear in the report panel only.
- The fee shows as "fee applies" on the course, and the exam note as an info rule in the report.

## Day 8: Set moves and seat board

**Goal:** move a student between sets with seat and clash checks.

**Scope:**
- **Rules:**
  - `SEAT_AVAILABLE`
  - `MOVE_NO_CLASH`
  - `MOVE_SAME_COURSE`
  - `SET_MIN_SIZE`: soft.
  - `SET_BALANCE`: soft.
  - The language-block shortcut: a language move is a seat check only.
- **Suggestions:** parallel sets with seats.
- **Endpoints:**
  - `POST /students/{id}/move/validate`
  - `GET /sets?grade=&course=`
  - `GET /timetable/student/{id}`
- **Screens:**
  - **Student moves:** search, current sets and timetable, target picker and live report. Submitting saves a `set_move` request.
  - **Seat board:** filled/capacity bars, filtered by block and course, with minimum size and balance flagged.
- **Reusable component:** a read-only `TimetableGrid` with Week A/B tabs.

**Acceptance:**
- Scenario 8 (a full set) returns `SEAT_AVAILABLE` and suggests the parallel set.
- A valid move passes, and the seat board shows the seat counts the move would produce.

**Status:** completed and tested, awaiting your review. Decisions made on 2 Dec 2026:
- **Scenario 8 data:** the seed caps `9L2CHI-1` at its current 17 students, so it's full. Its parallel sets `9L2CHI-2` and `9L2CHI-3`, in the same language block, have seats.
- **`SET_MIN_SIZE`:** uses each set's own `min_size`, with the `rules.yaml` threshold as the fallback. It flags a move when the source set ends up below its minimum. (Assumption.)
- **`SET_BALANCE`:** flags a move only when parallel sets end up more than 4 apart *and* the gap is wider than before. (Assumption.)
- **Clash check:** skipped when the source and target sets share a block. This covers every language move.
- **Seat counts:** the Student moves screen shows before→after counts for the source, the target and their parallel sets. The Seat board shows current counts.
- **Who submits:** the timetabler for any grade, and coordinators for their own grades. Approving a `set_move` request belongs to the approval queue (day 12).
- **Fix of 3 Dec 2026:** `SET_MIN_SIZE` and the Seat board's "below min" flag count a joint IB HL/SL pair as one class, because the pair is taught together in one room. This removed 120 false flags. The remaining 39 small sets (minority languages, EAL and some ab initio) really are taught on their own.

## Day 9: Placement

**Goal:** find every clash-free set combination for a new student.

**Scope:**
- **`app/placement.py`:**
  - Depth-first search over the candidate sets for each required course.
  - Prunes on seat, clash and language rules.
  - Books a Home Language tutor and room in the language block.
  - Ranks by fewest soft violations, then emptier sets, then fewest tutor bookings. Returns the top 10.
- **Endpoint:** `POST /placement/search`.
- **Screen:**
  - A profile form: grade, residency, MTL status, home language and required courses.
  - Ranked results, each with a timetable preview and report.
  - Choosing a result saves a `new_student` request.
- **Find sets:** an approved selection that differs from current enrolments can run placement for the changed courses, and creates a `set_move` request.

**Acceptance:**
- Scenario 7 (a new Korean-speaking IB student) returns ranked options using Korean in Group 1 or 2, within 2 seconds.
- Each option re-validates green.

**Status:** completed and tested, awaiting your review. Decisions made on 3 Dec 2026:
- **No tutor bookings:** following D5 (no external tutors), placement books no Home Language tutor or room, so the tutor-bookings ranking step doesn't apply.
- **Forms and bands as units:** a new G9–10 student joins a form's registration set together with that form's class sets, and a G7–8 student joins one band's sets. Placement searches over these units first, then over the remaining courses.
- **Scenario 7:** the Korean student is placed with Korean B in Group 2 (`11KORBSL-1`). Korean Language & Literature HL has no G11 set this year, so a Group 1 Korean choice is reported as "no set" instead of placed.
- **Placement rules:** `SEAT_AVAILABLE`, `MOVE_NO_CLASH` and `SET_BALANCE`, run for the whole combination, on top of the selection rules. Only combinations with no hard violation are listed.
- **`SET_BALANCE` per block:** it now compares only parallel sets in the same block, for moves, placement and the Seat board. Before, it compared `9GEO` sets across option blocks, which turned every grade 9 placement amber.
- **Search limit:** the search stops after 500 combinations (marked as a shortcut in the code). Grouping sets with the same lesson times keeps scenario 7 at 24 combinations, found in about 0.01 s.
- **Find sets:** an approved selection that differs from the student's enrolments keeps the current sets for unchanged courses and searches only the changed ones. Applying it creates one `set_move` request per changed set, each validated with the other moves applied.

## Day 10: Timetable change rules

**Goal:** every room, teacher, student and set rule for timetable changes is in code.

**Scope:**
- **Change types:** room change, lesson move, lesson swap and reassign.
- **Rules:**

  | Area | Rules |
  |---|---|
  | Rooms | `ROOM_FREE`, `ROOM_CAPACITY`, `ROOM_TYPE` |
  | Teachers | `TEACHER_FREE`, `TEACHER_QUALIFIED`, `TEACHER_LOAD` |
  | Students | `STUDENTS_FREE` |
  | Sets | `LESSON_COUNT_KEPT`, `SAME_DAY_LIMIT` |
  | Swaps | `SWAP_ATOMIC` |

- **`ROOM_TYPE` severity:** hard or soft per course, from config.
- **Suggestions:** free rooms of the right type, and free periods where the teacher and the whole set are free.
- **Endpoint:** `POST /requests/validate` for one change or several.

**Acceptance:**
- Each rule has its pass and fail tests.
- Scenario 1 returns `ROOM_FREE` with 3 lab suggestions.
- Scenario 2 returns `STUDENTS_FREE` naming the 4 students.
- Scenario 3 passes.

**Status:** completed and tested, awaiting your review. Decisions made on 3 Dec 2026:
- **Study is free time:** IB study periods don't count as a clash for `STUDENTS_FREE`, set moves or placement. Every seeded student is busy in all 50 periods, so without this no lesson move could ever pass. G7–10 have no study periods, so for them only swaps can pass.
- **Scenario 2 data:** the seed moves students between the parallel `11PHYHL` sets in one block (nobody's timetable changes), so that exactly 4 of `11ECOHL-1`'s students are in `11PHYHL-2`. It then holds one HL-only `11PHYHL-2` lesson in study time (`A-WED-P4`) and moves one other lesson out of `11ECOHL-1`'s room at that period, so the move fails on `STUDENTS_FREE` alone.
- **Scenario 1:** a room change of `9CHE-1`'s `B-MON-P2` lesson into a booked lab. Suggestions show the top 3 free rooms of the right type that fit the class, same building first.
- **Joint HL/SL pairs:** their shared lessons move, swap and change room or teacher together.
- **Swaps trade slots:** each lesson takes the other's period *and room*, so neither room is double-booked. A teacher's two lessons are checked as one change (`SWAP_ATOMIC`), so a swap passes even though each half alone would clash with the other.
- **Lesson moves keep their room.** When that room is booked at a suggested period, the suggestion names a free room too, and the move plus room change is checked together.
- **`ROOM_TYPE`:** hard when a specialist course (`specialist_rooms` in `rules.yaml`) is put in the wrong type of room, soft when another course leaves its usual type of room.
- **`TEACHER_FREE`** includes a part-timer's unavailable periods. **`TEACHER_LOAD`** uses each teacher's own limits, with `rules.yaml` as the fallback. With 5 periods a day and a daily limit of 5, only the cycle limit can actually be exceeded.
- **Registration periods** can't be changed or targeted (400). Teachers may change only their own lessons; the timetabler any lesson; coordinators get 403.
- **Suggestions** are given for a single change only (marked as a shortcut); a request with several changes gets its report without suggestions.

## Day 11: Viewer and request form

**Goal:** teachers request changes on screen; everyone views timetables.

**Scope:**
- **Endpoint:** `GET /timetable/{kind}/{id}` for a teacher, room, set or student, scoped by role.
- **Timetable viewer:** pick the kind and ID. Approved but un-applied changes are outlined, and the proposal being edited is highlighted.
- **Change request form:**
  - Pick lessons from your own timetable, then the request type, then the target.
  - A live report with suggestions you can click to fill the form.
  - Submitting calls `POST /requests`, which saves the request with its report and snapshot version.

**Acceptance:**
- As a teacher user, you run scenarios 1, 2 and 3 on screen.
- A teacher can't view another teacher's timetable: the API returns `403`.

**Status:** completed and tested, awaiting your review. Decisions made on 5 Dec 2026:
- **Viewer scope:** a teacher sees their own timetable and the sets they teach; other teachers, rooms and students return `403`. Coordinators see students and sets in their grades, and any teacher or room. The timetabler sees everything. `GET /timetable/student/{id}` keeps its Day 8 shape.
- **Approved-but-unapplied outline** moves to Day 12, when approvals exist. The lessons being edited are highlighted now, and a move's target period is outlined.
- **`lesson_move` takes an optional `room`,** so a "period in room" suggestion fills one change.
- **Scenario 3 as a teacher:** `teacher03` swaps their `7GEO-2` `A-TUE-P3` and `7HIS-2` `A-TUE-P5` lessons. *(Changed on 5 Dec 2026: the first choice, two `9CHE-1` lessons, changed nothing; see Day 12.)*
- **`POST /requests`** holds exactly one change (400 otherwise). It re-checks on the server and saves even a failing request, so the approver sees it. A reassign is stored as `teacher_reassign`.
- **`GET /timetable/options`** lists rooms, teacher codes and teaching periods for the form. Coordinators see a "not available" message on the form.

## Day 12: Approval workflow

**Goal:** approve, override or reject safely, with a full audit trail.

**Scope:**
- **Approval queue:**
  - Split by role and filtered by type and status, with status colours.
  - Requests checked against an older snapshot are re-checked automatically, with any status change shown.
- **Batch check:** `POST /requests/batch/validate` applies requests in order to one trial copy, and reports `BATCH_CONFLICT` with both request IDs.
- **`app/approval.py`:** re-validates, applies in one transaction, writes `audit_log` (before, after, actor, override reasons), bumps the snapshot and adds to `change_list`.
- **Errors:** a custom `StaleSnapshot` exception covers a race between a check and an approval.
- **Endpoints:**
  - `POST /requests/{id}/approve`
  - `POST /requests/{id}/override`: needs a reason for each soft rule.
  - `POST /requests/{id}/reject`: needs a reason.
  - `POST /changes/{id}/applied`
  - `GET /export/changes.csv`: stub format.

**Acceptance:**
- Scenario 9 (two room changes) is green for each alone and red as a batch.
- Approving a red request is refused.
- An amber approval without a reason is refused.
- The audit log shows before and after for each approval.
- Two concurrent approvals against the same snapshot can't both apply: the second re-validates or fails with `StaleSnapshot`.
- A failure partway through an approval leaves the database unchanged.

**Status:** completed and tested, awaiting your review. Decisions made on 5 Dec 2026:
- **Locking:** an approval locks the request row, then the snapshot row (`for update`), re-checks, writes, and bumps the version in one transaction. A second approval at the same moment waits, then re-checks against the new state.
- **`StaleSnapshot` (409):** an approval may send the snapshot version and status the approver saw. If the timetable has moved on and the re-check now gives a different status, the approval is refused with the new report. If the status is the same, it goes ahead.
- **Stale requests in the queue** are re-checked each time the queue loads, without saving the result. The stored report is kept, so "was green, now red: ROOM_FREE" shows until someone decides.
- **`new_student` approval is not in the demo:** creating a student needs a name, and the app shows students by ID only. These requests can be rejected but not approved.
- **Subject selections** go through the same approve, override and reject endpoints, using the Day 7 logic: coordinators approve, and the snapshot doesn't change. `/selections/{id}/approve` still works.
- **Change list:** one row per changed field of each lesson (period, room or teacher), and one row per set move. The CSV is a stub with the columns `request_id, seq, description, student, set, period, field, from, to`. **Mark applied** works per row; when every row of a request is marked, the request becomes `applied`.
- **Viewer:** the timetable API adds `pending` to each lesson. Lessons with approved changes not yet entered in iSAMS have a dashed amber outline.
- **Scenario 9 data:** `9CHE-1` and `8SCI-1` both at `B-MON-P2` into `L18`. No seed change.
- **Found while testing, fixed:** a swap trades period and room, so swapping two lessons of the *same* set changes nothing, and Day 11's scenario 3 demo passed only because of this. Any change that leaves the timetable as it is (that swap, a room change to the same room, a move to the same period) is now refused with `400`. The seed links `teacher03` to scenario 3's teacher (T101, who teaches `7GEO-2` and `7HIS-2`), so a teacher user runs scenario 3.

## Day 12b: Testing hardening

**Goal:** later adjustments can't quietly break earlier days' work. Every screen and every rule is checked automatically on every push.

**Why now:** before the LLM work (Day 13) and the Timetabling Solutions review start changing things. The same-set swap bug passed its test because the test checked a status, not the outcome.

**Scope:**
- **Regression rule:** in AGENTS.md (done on 5 Dec 2026). Bug fixes start with a failing test, tests check outcomes, and existing tests are never weakened without approval.
- **All 9 scenarios in one place:** `test_scenarios.py` covers scenarios 1–9. Each checks the exact result in BEHAVIOUR.md §7, and the outcome too where something is applied: which lessons, rooms and enrolments changed. Today they're spread over five files, and Day 14 expects them in this one.
- **Browser tests (Playwright):**
  - The 9 scenarios are clicked through on the real screens: change request, approval queue, subject selection, student moves and placement.
  - Also covered: the role switcher, and a teacher getting `403` for another teacher's timetable.
  - They run in CI against a seeded database, with a new CI job running the API and the built frontend.
- **Stress tests (Hypothesis):** thousands of random timetable changes and set moves are checked against rules that must always hold:
  - An approved change never double-books a room, teacher or student.
  - Every set keeps its lesson count.
  - A refused or failed approval leaves the database unchanged.
  - A change that passes is applied exactly as checked.
  - Checking requests together never gives a better result than checking them one by one.
  - A change that leaves the timetable as it is is always refused.
- **Coverage floor (pytest-cov):** CI prints which lines no test runs, and fails if coverage drops below the level measured at the end of this ticket.
- **API contract tests:** the shape of every response a screen reads (timetable, queue, reports, seat board) is pinned in a test, so changing one endpoint can't silently break a screen.
- **Flaky connections:** a test run once dropped its database connection ("Network is unreachable" on IPv6 via `host.docker.internal`). The local test setup will be made to use IPv4.

**Decisions needed before building:**
1. **New dev dependencies:**
   - backend: `pytest-cov` and `hypothesis`, via `uv add --dev`;
   - frontend: `@playwright/test`, via `npm install`, with Chromium only.

   They're test-only and never ship.
2. **CI time:** the browser job adds about 4–6 minutes to each push. The other jobs stay as they are.
3. **Coverage floor:** set at the measured level, rounded down to the nearest 5%, rather than a fixed target like 90%.
4. **Local pre-push check:** recommended off. CI already catches failures, and a slow local check tends to get skipped.

**Acceptance:**
- `test_scenarios.py` covers scenarios 1–9, and each test checks the outcome, not only the status.
- The Playwright suite runs scenarios 1–9 on screen in CI and passes.
- The Hypothesis tests run in CI with a fixed example budget, so runs are repeatable.
- CI fails when coverage drops below the floor. This is shown once by deleting a test on a scratch branch, then discarded.
- The full suite passes 3 times in a row locally, with no flaky failures.

**Status (5 Dec 2026): built, awaiting review.** All 4 decisions approved by the owner as proposed.
- **Scenarios:** `test_scenarios.py` covers 1–9 through the API. Where something is applied (1, 3, 8, 9) the test approves it and checks exactly which lessons, rooms or enrolments changed, and that nothing else did.
- **Browser tests:** `frontend/e2e/scenarios.spec.ts`, 12 tests: scenarios 1–9, the role switcher, a teacher refused another teacher's timetable, and a coordinator's queue. They check what the screen shows (rule codes, suggestions, the batch-conflict message) and approve nothing, so the seeded timetable is left as it was. A new `e2e` CI job seeds the database, starts the API and the built app, and runs them.
- **Stress tests:** `tests/test_stress.py`, 300 generated changes per property, fixed with `derandomize=True`. Covered: no double booking after a passing change or a run of them, lesson counts kept, no-op changes refused, and an approval applies exactly what was checked or nothing (12 examples through the database). Set moves aren't stress-tested yet; scenario 8 and the Day 9 tests cover them.
- **Corrected invariant:** "checking together is never better than one by one" is false. The two halves of a swap can each fail alone and pass together. It's replaced by "passing changes applied one after another stay clash-free", which is what approval in turn relies on.
- **Coverage:** measured at 97%; the floor is 95% (`backend/.coveragerc`), and CI prints the missed lines. The floor was shown failing locally rather than on a scratch branch: running one test file reaches 39% and the run exits 1.
- **Three clean runs:** 184 passed each time (about 3.5 minutes per run), with no connection drops.
- **Contract tests:** `tests/test_contracts.py` pins the fields of every response a screen reads.
- **Flaky connection:** not fixed. Forcing IPv4 in `compose.yaml` didn't hold, because Docker's `host-gateway` also resolves to IPv6, so the change was reverted. It didn't recur in the runs below; if it does, the next step is pointing `DATABASE_URL` at the Supabase container on the Docker network.
- **Audit fix:** any demo user could read the change list and its CSV, which hold every grade's student moves. Both endpoints are now timetabler-only, test first (`test_only_the_timetabler_reads_the_change_list`). The approval queue no longer asks for the list for coordinators, with a browser test for that.
- **Run time:** the backend suite now takes about 5 minutes locally, most of it the stress tests.

## Day 13: LLM

**Goal:** plain-English requests and plain-English explanations, with code still deciding everything.

**Scope:**
- **`app/llm/`:**
  - One provider-independent interface, with Gemini as the first provider. The exact Gemini model is chosen at the start of this ticket.
  - The API key lives in a backend environment variable only, never in frontend code.
  - Gemini proposes, asks and explains. It never decides validity, approves or rejects, writes to the database, or invents a room, teacher, period or set.
- **`POST /llm/parse`:**
  - Takes the user's text and their scoped records, and returns a structured change or a clarifying question.
  - The output is checked against a JSON schema, then validated with Pydantic, with one retry.
  - Code checks every ID against the user's scope.
  - A custom `ParseFailed` exception covers parsing that fails twice.
- **`POST /llm/explain`:** turns a report into 2–3 sentences citing rule codes, recommending only the engine's suggestions.
- **Frontend:** a text box on each request screen that fills the normal form for the user to confirm, and an Explain button on each report.
- **Evals:** `tests/llm_evals/` holds about 20 phrasings with the expected change for each. They run on demand, not in CI.
- **Your approval:** every prompt, schema and tool description needs your approval before it's used (AGENTS.md).

**Decisions (owner, 5 Dec 2026):**
1. Real staff initials may be sent to Gemini; student IDs never are. Use a paid-tier key.
2. Model: the newest stable Flash model the key can list, confirmed on the day.
3. New dependency: `google-genai`.
4. New environment variable: `GEMINI_API_KEY` in `backend/.env`. Without it, the LLM endpoints return `503` and the screens hide the LLM controls.
5. Scope: the change-request form only (room change, move, swap, reassign).
6. The parse and explain instructions, the context format and the reply schema were approved as shown in chat. They live verbatim in `backend/app/llm/prompts.py`. Gemini's structured output is used instead of tool calls, so there is no tool description.

**Acceptance:**
- At least 18 of the 20 evals parse correctly.
- An out-of-scope ID is rejected in code.
- Explain never mentions a room, period or set that isn't in the report.

**Status (5 Dec 2026): built; the live evals and the on-screen demo wait for a Gemini key.**
- **`backend/app/llm/`:**
  - `provider.py` holds the interface, Gemini, and `get_provider`, which answers `503` without a key;
  - `prompts.py` holds the approved text verbatim;
  - `parse.py` and `explain.py` do the work.
- **Parse:**
  - The reply is validated with Pydantic. The JSON schema is enforced by Gemini's structured output; there is no separate JSON-schema library.
  - IDs are resolved by the same `resolve()` the form uses: another teacher's lesson is `403`, and an invented record counts as a bad reply.
  - A bad reply gets one retry with the same prompt, so there is no extra recovery text to approve; a second bad reply is `ParseFailed` (`422`).
  - Question candidates outside the user's lessons are dropped.
- **Explain:** a reply naming any set, room, period, teacher or student not in the report, or citing a rule the report lacks, is replaced by the rule messages.
- **`/health`:** gains `llm` (true when a key is set), so the screens can hide the controls. The health and contract tests were updated for the new field; they still check everything they did.
- **Prompt size:** about 1,500 tokens for a teacher. For the timetabler it's about 59,000, because the approved context lists every lesson the user may touch. That's acceptable for the demo; narrowing it would change what the model receives, so it would need approval.
- **Tests:** `tests/test_llm.py` (11), with a fake provider. The evals are in `tests/llm_evals/run.py`.
- **Parked (owner, 5 Dec 2026), acceptance not met:**
  - **Model:** `gemini-3.8-flash`, the newest Flash the key lists.
  - **Live evals:** 12 of 20. Of the 8 failures, 7 were the free-tier key's limits (20 requests a day, "model busy" errors) and 1 was a real miss (a room left out).
  - **Ollama, tried as a free local option:** too slow and inaccurate on this laptop. qwen3.5:4b took 24–30 s and asked needless questions; qwen3:8b took 22–160 s and gave a wrong reply shape; thinking mode ran past 10 minutes.
  - **Next:** choose a provider (free hosted for the demo only, or paid Claude Haiku), then rerun the evals. The app works fully without an LLM.

## Day 14: Demo polish

**Goal:** a rehearsed demo that works from a fresh reset.

**Scope:**
- **Dashboard:** open requests by status, recent approvals, a seat summary and the snapshot version.
- **Scenario buttons:** `POST /demo/scenario/{n}` sets up each of the 9 scenarios and opens the right screen.
- **Reset:** `POST /demo/reset` restores snapshot 1 and clears requests. It deletes `change_requests` (the change list cascades, and audit and selection links are set to null) and restarts `change_request_seq`, so IDs start again at `R0001`.
- **Screen states:** empty, loading and error states on every screen.
- **UI review:** run the `web-design-guidelines` skill and fix its findings.
- **Demo script:** `docs/DEMO_SCRIPT.md`, the click-by-click script for SLT.

**Acceptance:**
- All 9 scenarios pass from a fresh reset, both on screen and in `test_scenarios.py`.
- One full rehearsal of the demo script runs without errors.

**Status (6 Dec 2026): built, awaiting review and your rehearsal.** Decisions approved by the owner:
1. A scenario button switches the demo user, opens the screen and shows a "what to click" card.
2. Reset and the scenario buttons are timetabler-only.
3. The LLM is off during the demo: `GEMINI_API_KEY` is commented out in `backend/.env`.
4. The demo runs on the realistic school. `seed.import_real --load` writes the copy that Reset demo reloads (`data/private/realistic_school.json`). Without it, the reset loads the synthetic school, as in CI.
5. IB PE and study periods are untimetabled (6 Dec 2026). Placement leaves out unexamined core courses that have no sets. The IB core block itself (TOK 4, PE 2, study 5) is still an open assumption in [BEHAVIOUR.md §6](BEHAVIOUR.md).

What was built:
- `app/demo.py` with `POST /demo/reset` and `POST /demo/scenario/{n}`. The reset keeps the audit log and adds a `reset` row.
- The dashboard: snapshot version, open requests by status, recent approvals, a seat summary, the scenario buttons and Reset demo.
- Shared loading and error states, now also on the seat board, the approval queue and the selection form.
- The web-design-guidelines review. Fixed: the Describe-it-in-words box gained a name and autocomplete, the request age uses `Intl.NumberFormat`, and some copy was corrected. Not changed: Title Case (the app uses sentence case throughout) and syncing filters to the URL (out of scope).
- `docs/DEMO_SCRIPT.md`.

Bugs fixed on the way, each with a failing test first:
- The TTS import dropped set-only cells, such as PE with no room. They now get the `NOROOM` placeholder.
- The state cache missed a reload that left the version unchanged. It is now keyed on version and load time.

On the realistic school, scenario 3 now uses the German swap 07L1GerP ↔ 08FLGermP. The Japanese sets chosen earlier are taught together, so swapping them is correctly red (`LESSON_COUNT_KEPT`).

**Rehearsal (6 Dec 2026), on the realistic school from a fresh reset.** All 9 scenarios ran; scenario 9's approval took the snapshot to v2, and the final reset brought it back to v1. Fixed, each with a failing test first:
- Switching the demo user kept the last user's half-made change on screen. Each screen now starts afresh.
- Lessons without a room showed "NOROOM", and the room picker offered it as a room. They now show "—", and the picker leaves it out.

Script and card changes (owner approved the recommendation):
- Scenario 5 can't be entered as first written: with Group 2 empty the form fits only 5 subjects. It now uses an International student with 5 subjects, so `LANG_MTL_SCPR` no longer appears. `IB_GROUPS_1_TO_5` still shows, along with 3 reds that follow from having 5 subjects.
- The cards use the screens' own labels. Scenario 2 says how many students clash, as the screen does. Scenario 8 points to 10FLChiR, because 10FLChiS has no students.

Fixed after the rehearsal: `ROOM_FREE` treated the NOROOM placeholder as a real room, so moving one roomless lesson onto another's period reported a false room clash. It now skips NOROOM.

## Deploy 1: Sign-in for the live site

**Status (6 Dec 2026): built, awaiting review.** Deployment plan approved by the owner: the frontend on Vercel, the API on DigitalOcean App Platform (Singapore) and the existing Supabase Pro database. Sign-in comes first, because on a public URL anyone could send `X-Demo-User: timetabler`.

Decisions approved by the owner:
1. Supabase Auth with an emailed one-time code. The owner sets up an SMTP sender in the cloud project.
2. On the live site, only the signed-in timetabler sees the role switcher. Everyone else is fixed to their own demo user.
3. `audit_log` also records the signed-in email.
4. The sign-in list starts with the owner, as timetabler. Emails go straight into the cloud database, never into the repo.

Build:
- Sign-in is on when `SUPABASE_URL` is set (API) and `NEXT_PUBLIC_SUPABASE_URL` is set (web). Without them the app keeps the demo role switcher, as on localhost and in CI.
- The API checks the Supabase token against the project's published signing keys, then maps the email to a demo user through a new `app_users` table. An email not on the list gets 403.
- Tests: no token, a bad token, an email not on the list, a non-timetabler trying to switch, and the email in the audit log.

- The sign-in email carries the code: `supabase/templates/magic_link.html`, set in `supabase/config.jsonc` for local Supabase. The cloud project needs the same template and an SMTP sender.

Shown working on local Supabase, with two made-up `.test` accounts that were removed afterwards:
- An email not on the list gets no code.
- The teacher signs in with the emailed code and sees only their own screens, with no switcher.
- The timetabler signs in as themselves, runs scenario 1 as the teacher, and resets the demo. The audit row records `owner@school.test`.

Not done: no browser test covers the sign-in page. The e2e suite runs with sign-in off, and the API side is covered by `tests/test_sign_in.py`.

Next: how Reset demo works on the server (its school copy lives only on the dev machine).
