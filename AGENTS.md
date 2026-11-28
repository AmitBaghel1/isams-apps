# Agent instructions

## Never decide alone

* Never change what the model receives without the lead's approval: prompts, tool names and descriptions, schemas, result envelopes, error or recovery text, retrieved-context format. Draft it with the `llm-instructions` skill.
* Never change a shared contract (database schema, API shapes, evidence object, environment variables) or another owner's folder without an approved plan.

## Instructions

* Before starting an unrelated feature, commit your work and create a new branch.
* Never commit to `main` directly. Do the work on your branch; `main` only changes through the merge step below.
* Describe the plan and the feature's behaviour first. Implement after approval.
* Work on one thing at a time. "Done" means shown working through the UI or API with seeded data. If you couldn't run it, say so.
* Keep changes focused. Don't refactor, reformat or rename outside the task.
* No AI co-author or "generated with" lines in commits or PRs.
* IMPORTANT: After the implementation is complete, spawn an expert subagent for reviewing the changes against the target: `main`.
* After the feature is complete and the expert review's findings are fixed, merge the branch into `main` locally and push `main` to the remote: `git switch main`, `git pull`, `git merge --no-ff <branch>`, `git push origin main`.

## Product rules

1. Every result carries evidence: the rule code and the records involved (student, set, room, period IDs).
2. Validity is decided in code by the rules engine. The LLM only turns plain English into a structured change and explains reports; it never decides pass/fail and never invents a room, period or set. Screens, API and LLM all use the same engine functions.
3. The curriculum lives in `config/*.yaml`. Don't edit it without the lead's approval.
4. iSAMS is the master. The app never writes to iSAMS; it produces a change list.
5. Dummy data only. Never load real student or staff records.

## Dependencies

* Never edit package manifests or lockfiles by hand. Backend: `uv add <package>`. Frontend: `npm install <package>@latest`. Install the latest stable version.
* Add shadcn components with the CLI, for example `npx shadcn@latest add card`.

## Backend

Python 3.12 with `uv`, FastAPI, Supabase Postgres (local via `supabase start` in Docker). Schema changes are SQL migrations in `supabase/migrations/`, run with the Supabase CLI.

* Use custom exceptions where callers need to tell failures apart.
* Use TDD for critical features.
* After implementing features in the backend run `ruff check` and `ty check` and fix every issue.

## Frontend

Next.js (App Router) with TypeScript and shadcn/ui. The frontend never decides whether a change is valid: it calls the FastAPI `/validate` endpoints.
