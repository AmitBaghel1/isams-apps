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

1. Every answer carries evidence: a document or a record.
2. Calculations live in code; the LLM writes text. Dashboards and answers use the same functions.

## Dependencies

* Never edit package manifests or lockfiles by hand. Backend: `uv add <package>`. Frontend: `npm install <package>@latest`. Install the latest stable version.
* Add shadcn components with the CLI, for example `npx shadcn@latest add card`.

## Backend

Python 3.13 with `uv`, FastAPI, PostgreSQL 16 with pgvector, Alembic.

* Use custom exceptions where callers need to tell failures apart.
* Use TDD for critical features.
* After implementing features in the backend run `ruff check` and `ty check` and fix every issue.
