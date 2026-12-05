# Agent instructions

The project owner is the sole developer and decision-maker. "Approval" below means their explicit approval in chat.

## Never decide alone

* Never change what the model receives without the owner's approval: prompts, tool names and descriptions, schemas, result envelopes, error or recovery text, retrieved-context format. Show the exact text before using it.
* Never change a shared contract (database schema, API shapes, evidence object, environment variables) without an approved plan.
* The curriculum files are protected. Never modify these without explicit approval:
  * `config/curriculum_2027.yaml`
  * `config/ib_groups.yaml`
  * `config/languages.yaml`
  * `config/rules.yaml`
* Never treat an assumption as confirmed school policy. The open assumptions are listed in [docs/BEHAVIOUR.md §6](docs/BEHAVIOUR.md) and include:
  * The IB core block: TOK 4, PE 2, study 5.
  * Hindi as MTL-in-lieu.
  * Set-size thresholds, room-type requirements and teacher-load thresholds.
  * IB HL/SL availability.

## Workflow

* Use [docs/TICKETS.md](docs/TICKETS.md) as the schedule. Work one ticket at a time, and implement only that ticket.
* **Before implementing a ticket:**
  1. Explain the intended implementation.
  2. List its dependencies and assumptions.
  3. Name any decision that needs the owner's approval.
  4. Stop and wait if a business or curriculum decision is needed. Don't invent an answer.
* **After implementing a ticket:**
  1. Run the tests, linting and type checks.
  2. Demonstrate the ticket on seeded data, through the UI or API.
  3. Report the actual results, including failures.
  4. Stop and wait for the owner's review before starting the next ticket.
* **Done** means shown working through the UI or API with seeded data. If you couldn't run it, say so.
* **Git:**
  * Committing directly to `main` is fine. Branches are optional, and there are no pull requests.
  * Push to `origin`; CI runs on every push.
  * Don't create extra branches or Git workflow complexity.
* **Regression rule** (decision of 5 Dec 2026):
  * Every bug fix starts with a failing test that reproduces the bug.
  * Every ticket adds tests that check its outcome (what changed, and where), not only a status.
  * Never weaken, skip or delete an existing test to make a change pass without the owner's approval. If a test's input must change, say so and keep what it covers.
  * The whole test suite passes before every commit, not only the tests for the current ticket.
* Keep changes focused. Don't refactor, reformat or rename outside the task, and don't build future tickets' features early.
* No AI co-author or "generated with" lines in commits.

## Product rules

1. **Evidence:** every result carries evidence, meaning the rule code and the records involved (student, set, room and period IDs).
2. **Code decides validity.** The Python rules engine is the only authority on whether a change is valid. Screens, the API and the LLM all use the same engine functions.
3. **Severity:**
   * **Hard** violations block approval.
   * **Soft** violations need an override reason.
   * **Info** results never block.
4. **The curriculum** lives in `config/*.yaml`. See the protected files above.
5. **iSAMS:** it is the master. The app never connects to real iSAMS data and never writes to iSAMS; it produces a change list.
6. **Data** (decision of 29 Nov 2026):
   * The demo runs on the school's real timetable exports, held on the dev machine only.
   * Staff appear by initials only, and students by ID only. The importer drops name columns, even when the source file has them.
   * Real export files live in `data/private/`, which git ignores. They're never committed, never pasted into docs, tickets or commit messages, and never sent to external services.
   * Exception (decision of 5 Dec 2026): the demo school built from them may also be loaded into the owner's cloud Supabase project. It keeps real set, course and room codes and staff initials, with synthetic student IDs and names. Real student IDs and names never leave the dev machine.
   * CI and the tests use the synthetic seed (`backend/seed/`). It is also the fallback demo school.
   * Gemini may receive real staff initials (decision of 5 Dec 2026). It never receives student IDs or names: the LLM only handles lesson changes. Use a paid-tier Gemini key, since the free tier may use prompts to improve Google's products.

## Security and data integrity

* **Demo login, not real authentication.** The role switcher is a demo mechanism for a localhost demonstration, not production authentication. Don't describe it as production-grade. The backend still enforces the selected demo user's role and scope on every request.
* **One source of truth.** `lessons` is the single source of truth for who is where and when. Student timetables are always derived from enrolments, sets and lessons, and never stored.
* **Snapshot version:**
  * Every applied change increments the snapshot version.
  * Approval re-validates against the latest snapshot.
  * The version check and the applied change happen in one transaction, and are locked so that concurrent approvals can't overwrite each other.
* **No partial changes.** A failed transaction leaves no partial change.
* **Audit:** every approval records before-and-after audit information.

## LLM (day 13 only)

* **Provider:** Gemini, called through a provider-independent interface in `backend/app/llm/` so the provider can be changed later.
* **Timing:** don't implement it before day 13.
* **Gemini may:**
  * interpret plain-English requests,
  * produce structured change proposals,
  * ask clarifying questions,
  * explain validation reports in plain English.
* **Gemini must not:**
  * decide whether a change is valid,
  * override Python rules,
  * approve or reject requests,
  * modify the database,
  * invent a room, teacher, period or set.
* **Checking its output:** all structured output is validated in code, checked against the user's scope, and passed through the rules engine.
* **API keys** live only in backend environment variables, never in frontend code.
* **Approval:** every prompt, schema and tool description is shown to the owner for approval before it's used.

## Scope guards

* **Teacher requests** use the in-app request form (day 11). Don't add Google Forms or Google Sheets integration unless the owner approves it; a Forms/CSV import may come in a later phase.
* **No new frameworks or services** without a clear reason and approval.

## Dependencies

* Never edit package manifests or lockfiles by hand:
  * Backend: `uv add <package>`.
  * Frontend: `npm install <package>@latest`.
* Install the latest stable version.
* Add shadcn components with the CLI, for example `npx shadcn@latest add card`.

## Backend

* **Stack:** Python 3.12 with `uv`, FastAPI, and Supabase Postgres, run locally with the Supabase CLI and Docker (`npx supabase start`).
* **Migrations:** schema changes are SQL migrations in `supabase/migrations/`, not Alembic.
* **Running it:** the API, tests and linters run in Docker (`docker compose`), because Windows Smart App Control blocks compiled Python modules on the dev machine. See the README.
* **Exceptions:** use custom exceptions where callers need to tell failures apart.
* **Tests:** use TDD for critical features. Tests use pytest.
* **Checks:** after backend changes, run `ruff check`, `ruff format --check` and `ty check`, and fix every issue.

## Frontend

* **Stack:** Next.js (App Router) with TypeScript, Tailwind CSS and shadcn/ui.
* **Validity:** the frontend never decides whether a change is valid. It calls the FastAPI `/validate` endpoints.
