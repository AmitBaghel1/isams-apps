# Timetable Change Checker

A demo that checks every timetable change, set move and subject choice against the 2027 High School curriculum and the live timetable before anyone approves it. It runs on dummy data only and never writes to iSAMS.

**Docs:**
- [docs/BEHAVIOUR.md](docs/BEHAVIOUR.md): how the app behaves.
- [docs/BUILD_PLAN.md](docs/BUILD_PLAN.md): the build plan.
- [docs/TICKETS.md](docs/TICKETS.md): the 14 day tickets.
- [AGENTS.md](AGENTS.md): rules for coding agents.

## Layout

| Folder | What's in it |
|---|---|
| `backend/` | FastAPI rules engine (Python 3.12, `uv`) |
| `frontend/` | Next.js + shadcn/ui web app |
| `supabase/` | Local Supabase config and SQL migrations |
| `config/` | Curriculum rules as YAML (from day 3) |
| `backend/seed/` | Dummy-school generator and greedy timetabler |

## Run it locally

**You need:** Docker Desktop and Node 24. Supabase's CLI runs through `npx`, so there's nothing else to install.

**Why the API runs in Docker:** Windows Smart App Control on the dev machine blocks the unsigned compiled modules the Postgres driver needs. Running the API, its tests and its linters in a Linux container avoids that, and matches how Render will host it.

### 1. Start the database

```powershell
npx supabase start
```

This starts Postgres on `localhost:54322` and applies the migrations in `supabase/migrations/`. Supabase Studio opens at http://localhost:54323.

To wipe the database and re-apply every migration:

```powershell
npx supabase db reset
```

### 2. Load the demo school

```powershell
docker compose run --rm api uv run --no-sync python -m seed.generate
```

This builds the synthetic school from `config/*.yaml` with a fixed random seed. It's modelled on the real school at its real size: about 1,360 students, 200 staff, 120 rooms and a clash-free timetable. It takes about a minute. It replaces everything and resets the snapshot to v1. Run it again after every `npx supabase db reset`, since the database tests expect a seeded school.

**The realistic school (dev machine only).** It's built from the real exports in `data/private/`: `class_lists.csv` from iSAMS and `teacher_timetables.xlsx` from TTS. It keeps the real set codes, lessons, rooms and staff initials. Students get synthetic IDs and names. The first command prints a load report; add `--load` to replace the school:

```powershell
docker compose run --rm api uv run --no-sync --with openpyxl python -m seed.import_real
```

```powershell
docker compose run --rm api uv run --no-sync --with openpyxl python -m seed.import_real --load
```

The tests expect the synthetic school, so run `seed.generate` before the checks, and load the realistic school again afterwards.

`--load` also writes `data/private/realistic_school.json`, the copy that the dashboard's **Reset demo** button reloads. Without that copy, Reset demo loads the synthetic school.

### 3. Start the API

```powershell
docker compose up -d api
```

The API runs at http://localhost:8000, with docs at http://localhost:8000/docs. Code changes in `backend/` reload automatically.

### 4. Start the web app

```powershell
cd frontend; npm install; npm run dev
```

The app runs at http://localhost:3000. The header badge reads **API ok · DB ok · v1** when the API and the database are both up.

## Running the demo

Follow [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md). As the timetabler, the dashboard has a button for each of the nine scenarios and a **Reset demo** button. A scenario button sets the scenario up, switches to the right demo user and opens the screen, with a card saying what to click.

## Sign-in (the live site only)

Locally and in CI, the role switcher stands in for sign-in. On the live site, people sign in with an emailed code (Supabase Auth). Sign-in is on when these are set:

- API: `SUPABASE_URL`.
- Web app: `NEXT_PUBLIC_SUPABASE_URL` and `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`.

To let someone in, do both of these in the cloud project:

1. Add them in Supabase (Authentication → Users → Add user). The sign-in form never creates accounts.
2. Map their email to a demo user: `insert into app_users (email, username) values ('name@school.example', 'timetabler');`. Use lower case.

Only a signed-in timetabler sees the role switcher. The audit log records the signed-in email.

For the code to arrive, the cloud project needs two things:

- An SMTP sender (Authentication → SMTP Settings).
- The code in the Magic link email template. Copy it from [supabase/templates/magic_link.html](supabase/templates/magic_link.html).

## The LLM (optional)

Plain-English requests and the Explain button use Gemini. Put a paid-tier key in `backend/.env` (git ignores it):

```
GEMINI_API_KEY=your-key
```

Then restart the API (`docker compose restart api`). The key is commented out for the demo (decision 3, Day 14). Without a key, the app works as before and the LLM controls stay hidden. The tests never call Gemini. The 20 evals do, so they run only on demand:

```powershell
docker compose run --rm api uv run --no-sync python -m tests.llm_evals.run
```

## Checks

These are the same checks CI runs on every push. Backend checks run in the API container:

```powershell
docker compose run --rm api uv run --no-sync python -m pytest -q --cov
```

This takes about 5 minutes, most of it the Hypothesis stress tests (`tests/test_stress.py`). `--cov` fails the run if coverage drops below the floor in `backend/.coveragerc`.

```powershell
docker compose run --rm api sh -c "uv run --no-sync ruff check && uv run --no-sync ruff format --check && uv run --no-sync ty check"
```

Frontend checks:

```powershell
cd frontend; npm run lint; npm run build
```

Browser tests (Playwright) click through the demo scenarios. They need the API running and a freshly seeded school, and they leave a submitted request behind, so reseed afterwards. Install Chromium once with `npx playwright install chromium`, then, with the web app running on port 3000:

```powershell
cd frontend; npx playwright test
```

Set `$env:E2E_BASE_URL` to test a dev server on another port.

## Adding dependencies

Never edit manifests or lockfiles by hand.

- **Backend:** run `uv add <package>` in `backend/`, then `docker compose build api`.
- **Frontend:** run `npm install <package>@latest` in `frontend/`.
- **shadcn components:** run `npx shadcn@latest add <component>`.
