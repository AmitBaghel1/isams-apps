# Build plan: Timetable Change Checker demo

**Goal:** a clickable demo for SLT in **14 working days**. It shows that every timetable change, set move and subject choice is checked against the 2027 curriculum and the live timetable before approval.

**How each module behaves:** [BEHAVIOUR.md](BEHAVIOUR.md). **Source requirements:** the Demo Project Blueprint (27 Nov 2026).

**Team:** you're the sole developer and decision-maker. You own the curriculum rules and approve each ticket's plan. Claude Code works one ticket at a time and commits to `main`, following the workflow in AGENTS.md.

## 1. Decisions made

| Topic | Decision |
|---|---|
| Backend | Python 3.12, FastAPI, dependencies managed with `uv` |
| Database | Supabase Postgres, run locally with `supabase start` in Docker. Migrations are SQL files in `supabase/migrations/`, run by the Supabase CLI. No Alembic. |
| Frontend | Next.js (App Router) + TypeScript + Tailwind CSS + shadcn/ui |
| Source control and CI | GitHub. CI runs on every push. Commits go directly to `main`, with no pull requests. |
| Checks | pytest, Ruff and ty for the backend; ESLint and `next build` for the frontend |
| Login | Demo role switcher. This is a demo mechanism, **not production authentication**. The backend enforces the selected user's role and scope on every request. No Supabase Auth in the demo. |
| LLM | **Gemini**, behind a provider-independent interface (day 13 only). It turns plain-English requests into structured proposals and explains reports. The rules engine still decides validity. |
| Hosting | Localhost for the build and the demo. Render (API), Vercel (web) and Supabase in the Singapore region come after the demo. |
| Duties | Not modelled |
| Data | The school's real TTS/iSAMS exports, imported locally from `data/private/` (git-ignored). Staff by initials and students by ID only, with no names. The synthetic seed stays for CI, the tests and as a fallback. |
| Scope | All four modules: subject selection, set moves + placement, timetable changes, approval queue + audit |

## 2. Repository layout

Changes from the blueprint:
- `frontend/` is Next.js, not Vite.
- `supabase/` holds the migrations.
- The backend gains `llm/` and `auth.py`.
- There's no `requirements.txt`, because `uv` manages `pyproject.toml` and `uv.lock`.

```
isams-apps/
├── AGENTS.md  SKILLS.md  README.md
├── docs/                      # BUILD_PLAN.md, BEHAVIOUR.md, adr/
├── config/                    # curriculum as data; agents don't edit without your approval
│   ├── curriculum_2027.yaml   # programmes, slots, lesson counts, option rules, IB core block
│   ├── ib_groups.yaml         # groups, HL/SL offers, ESS in groups 3 and 4, ab initio
│   ├── languages.yaml         # MTL list, MTL-in-lieu, home languages
│   └── rules.yaml             # each rule on/off + severity + thresholds
├── backend/                   # uv project
│   ├── pyproject.toml  uv.lock
│   ├── app/
│   │   ├── main.py  db.py  auth.py  models.py  config.py
│   │   ├── state.py           # snapshot loader; apply(change) -> trial copy
│   │   ├── engine.py          # validate(state, changes) -> Report
│   │   ├── rules/             # base.py + one module per rule family
│   │   ├── suggest.py         # free rooms / periods / parallel sets
│   │   ├── placement.py       # new-student search + ranking
│   │   ├── approval.py        # re-validate, apply, audit, version bump
│   │   ├── llm/               # provider interface, parse_request, explain_report
│   │   ├── io_csv.py          # change list export (stub)
│   │   └── routers/
│   └── tests/                 # fixtures/, one test file per rule module, test_scenarios.py
├── seed/                      # generate.py, timetabler.py, scenarios.py, output/
├── supabase/                  # config.toml, migrations/, seed loading
└── frontend/                  # Next.js app: app/, components/, lib/api.ts
```

## 3. Data model

These are the blueprint's tables with one dropped and four added.

- **Curriculum:** `programmes`, `courses`, `languages`, `selection_slots`.
- **Timetable:** `periods`, `rooms`, `teachers`, `blocks`, `sets`, `lessons`, `students`, `enrolments`.
- **Requests:** `change_requests`, `audit_log`.
- **Dropped:** `duties`.
- **Added:**
  - `snapshot`: a single row holding the current version.
  - `student_selections`: approved subject choices per student.
  - `demo_users`: the role switcher's users and the scope of each.
  - `change_list`: approved changes waiting to be entered in iSAMS.

Two invariants from the blueprint hold:
- **`lessons` is the only source of "who is where when".** Student timetables are always derived from it.
- **Every applied change bumps the snapshot version.**

## 4. Milestones

> **Superseded:** the schedule is now 14 working days, one ticket per day, in [TICKETS.md](TICKETS.md). The table below is the original 10-day outline and is kept for reference.

Each day ends with something you can click or run.

- **"Done"** means you've seen it working through the UI or API on seeded data.
- **The workflow** is in AGENTS.md:
  - Before a ticket: its plan, dependencies, assumptions and the decisions you need to make.
  - After a ticket: tests, lint and type checks, a demo on seeded data, and a report of the actual results.
  - Then a stop for your review.
- **Git:** commits go directly to `main`. Branches are optional, and there are no pull requests or mandatory review agents.

| Day | Milestone | Built | Done when | Scenarios |
|---|---|---|---|---|
| 1 | **M0 Skeleton** | Monorepo. `uv` FastAPI with `/health`. Next.js + shadcn shell with the role switcher. Local Supabase with migration 001 (the full schema). GitHub Actions CI running `ruff`, `ty`, `pytest` and `next build`. | The web app shows the API's health and the role switcher; CI passes | — |
| 2 | **M1 Curriculum + school** | `config/*.yaml` drafted from the prospectus. `seed/generate.py` and a greedy block timetabler, loaded into Supabase. | Tests prove the seeded school is clash-free and every student totals 50. **You check the YAML against the prospectus.** | — |
| 3 | **M2a Engine core** | `state.apply`, the Violation and Report types, the rule registry, rule switches from `rules.yaml`, `/selections/validate`. Selection rules for G7–8 and FC, plus the language rules. Built test-first. | Tests pass for each rule's pass and fail fixture | 6 |
| 4 | **M2b Selection checker** | IGCSE and IB rules. The subject-selection screen with live rules, a running lesson total and fee and exam badges. Saving and approving selections. | You run 4, 5 and 6 on screen | 4, 5, 6 |
| 5 | **M3a Set moves + seat board** | Seat and move rules, `/students/{id}/move/validate`, the student-move screen, the seat board, the timetable viewer for a student. | You move a student and see the seat board update | 8 |
| 6 | **M3b Placement** | The placement search and ranking, `/placement/search`, the placement screen, Home Language tutor booking, and Find sets from an approved selection. | Scenario 7 returns ranked options in under 2 s | 7 |
| 7 | **M4 Change checker** | Room, teacher, student and set rules, swaps, suggestions, the full timetable viewer, and the teacher change-request form. | You run 1, 2 and 3 as `teacher` users | 1, 2, 3 |
| 8 | **M5a Approval workflow** | Submit, the approval queue split by role, stale re-checks, batch check, approve, override and reject, apply in one transaction, the audit log, the change list and CSV export. | Scenario 9 is caught; the audit log shows before and after | 9 |
| 9 | **M5b LLM** | The `llm/` interface. A parser from plain English to a structured change, with a schema, Pydantic validation, one retry and code-side scope checks. The Explain button. About 20 eval cases. | 18 of the 20 eval phrasings parse to the expected change; Explain cites only engine suggestions | — |
| 10 | **M6 Demo polish** | The dashboard, scenario buttons, Reset demo, empty and error states, a UI review with the web-design-guidelines skill, the demo script, and a full rehearsal. | All 9 scenarios pass from a fresh reset, on screen and in `test_scenarios.py` | All |

### If the schedule slips

Cut in this order and keep the rest:

1. The LLM Explain button.
2. Plain-English requests for set moves and placement. Keep them for teacher requests.
3. `TEACHER_LOAD` and `SET_BALANCE`.
4. Find sets from a selection. Placement still works from its own form.
5. The CSV export, which becomes an on-screen change list only.

Hosting is never on the demo's critical path.

## 5. How each part is built

- **Rules engine:**
  - Each rule is a pure function `rule(trial_state, change) -> list[Violation]`, registered with its code and the request types it applies to.
  - Its severity comes from `rules.yaml`.
  - The engine works on an in-memory `State` loaded from the snapshot, so a 600-student school validates in milliseconds.
- **`state.apply`:**
  - Returns a new State, so a trial copy never touches the database.
  - A batch applies its changes in order to one State.
  - The approver re-runs the same code before writing to the database.
- **Greedy timetabler** (seed only):
  - Places each block's periods so every set in the block shares them.
  - Assigns teachers and rooms, and retries on a clash.
  - Its output is tested to be clash-free, but it doesn't have to be a good timetable.
- **Placement search:**
  - Depth-first over the candidate sets for each required course.
  - Prunes any branch as soon as a seat or clash check fails.
  - Language blocks are parallel, so language choice is a seat check only.
  - Results are capped at the top 10 by the ranking in BEHAVIOUR.md §5.3.
- **LLM:**
  - Gemini sits behind a provider interface in `backend/app/llm/`, and its key is a backend environment variable only.
  - Every prompt, tool description and schema needs your approval before it's used, under AGENTS.md "Never decide alone".
  - Gemini proposes, asks and explains. It never decides validity, approves, writes to the database, or invents rooms, teachers, periods or sets.
  - The LLM sees only the user's text and their scoped record list, or a report. Its output is always checked in code.
  - The eval cases live in `backend/tests/llm_evals/` and run on demand, not in CI.
- **Approval integrity:**
  - The version check and the applied change run in one transaction, holding the `snapshot` row lock (`select ... for update`), so two approvals can't both apply against the same version.
  - A failed approval rolls back completely and leaves no partial change.
  - Every approval writes before-and-after JSON to `audit_log`.
- **Errors:** custom exception types (`OutOfScope`, `StaleSnapshot`, `UnknownRecord`, `ParseFailed`) map to clear API errors that the UI shows as they are.
- **Tests:**
  - Test-first for the rules, `state.apply`, placement, approval and the batch check.
  - One test file per rule module, with tiny hand-made fixtures.
  - `test_scenarios.py` runs all 9 scenarios against the seeded school.

## 6. API

These are the blueprint's endpoints plus the ones below.

| Method | Path | Purpose |
|---|---|---|
| GET | `/me`, `/demo/users` | Current demo user and scope; users for the role switcher |
| POST | `/selections` and `/selections/{id}/approve` | Save and approve a subject selection |
| POST | `/requests/batch/validate` | Check several requests together |
| POST | `/requests/{id}/override` | Approve amber with an override reason for each soft rule |
| POST | `/changes/{id}/applied` | Mark a change as entered in iSAMS |
| POST | `/llm/parse` | Turn plain English into a structured change (not saved) |
| POST | `/llm/explain` | Explain a report in plain English |

Every endpoint that changes something has a matching `/validate` endpoint that saves nothing.

## 7. Protected files and unconfirmed assumptions

- **Protected:** `config/curriculum_2027.yaml`, `config/ib_groups.yaml`, `config/languages.yaml` and `config/rules.yaml`. They're drafted on day 3 and approved by you. After that, they change only with your explicit approval.
- **Assumptions, not school policy:** these are working assumptions for the demo and must not be presented as confirmed school policy:
  - The IB core block: TOK 4, PE 2, study 5.
  - Hindi as MTL-in-lieu.
  - Set-size thresholds.
  - Room-type requirements.
  - Teacher-load thresholds.
  - IB HL/SL availability and the other open curriculum points in section 8.
- **Where they're listed:** each appears in BEHAVIOUR.md §6, with who needs to confirm it.

## 8. Still open (assumed for the demo)

These need answers before real data, not before the demo. Each has a demo assumption in BEHAVIOUR.md §6.

1. **IB core block:** the real split of the 11 non-subject lessons.
2. **IB blocks:** which HL combinations are blocked by timetable blocks.
3. **IB Group 1 SL:** which languages are Literature and which are Language & Literature.
4. **IGCSE Additional Maths:** when it's offered, and how it affects lesson counts.
5. **Home Language tutors:** who they are, which rooms they use, and whether some lessons are after school.
6. **MTL-in-lieu:** which languages are approved, and who records the approval.
7. **Set sizes:** minimum and maximum per course, and the balance tolerance.
8. **Specialist rooms:** which courses must have one (hard) and which only prefer one (soft).
9. **Teacher load:** limits per day and per cycle, and part-time patterns.
10. **PDPA:** the school policy on an external app, and whether to use the Supabase Singapore region when hosted.
11. **iSAMS exports:** the exact column formats, and how changes go back in (by hand, CSV import or API).
12. **LLM:** the provider is Gemini; the exact Gemini model is still to be chosen on day 13. The key is kept in a backend environment variable.
