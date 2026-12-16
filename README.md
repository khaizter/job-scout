# Job Scout

Daily pipeline that saves onlinejobs.ph **Job Posts** (see `GLOSSARY.md`, `docs/adr/`).

## Setup

Needs [uv](https://docs.astral.sh/uv/) and Docker.

```sh
cp .env.example .env   # then fill in the values
uv sync
```

### First-time setup (production)

1. Clone the repo and `cp .env.example .env`.
2. In `.env`, set `DATABASE_URL` to Supabase's **session pooler** URL (where
   to find it and its exact form: [Migrate Supabase](#migrate-supabase), set-up
   step 2), and `BACKUP_DIR` to a cloud-synced folder.
3. On GitHub, create the Environment `production` with the secret
   `DATABASE_URL` set to the same session pooler URL (see
   [Migrate Supabase](#migrate-supabase)). Then run the **Check** workflow
   by hand from the Actions tab: its **Migrate Supabase** job brings Supabase
   to the newest migration. Every later merge to `main` does this by itself.
   (Running the migrations by hand is the fallback, see [Migrations](#migrations).)
4. Register the daily task (see [Daily schedule](#daily-schedule)).

### Recovering on a new PC

1. Install Docker Desktop and uv, clone the repo, and recreate `.env` as above
   (same Supabase URL and backup folder).
2. `docker compose up -d --wait db` and `docker compose build scraper`.
3. If Supabase itself was lost, restore the newest dump in `BACKUP_DIR`
   (see [Restore a dump](#restore-a-dump)).
4. Register the daily task again.

## Check (lint, types, tests)

One command, works on Windows, macOS and Linux:

```sh
uv run scripts/check.py
```

It starts the local Postgres (`docker compose up -d --wait db`), then runs
`ruff check`, `ruff format --check`, `pyright` (strict) and `pytest`.
Tests use `TEST_DATABASE_URL` and never touch Supabase.

To run several checkouts side by side, give each its own Compose project and
host port, e.g. `COMPOSE_PROJECT_NAME=job-scout-b DB_PORT=55433` (and point
`TEST_DATABASE_URL` at that port).

## Tests

Test folders mirror the source packages in `src/`, plus `scheduling/`:

| Folder | Covers |
| --- | --- |
| `tests/scraping/` | the page fetcher, the structure check |
| `tests/storage/` | the Postgres Store, the store contract, the migrated test database, the `label` table, backup |
| `tests/scrape_run/` | the Scrape Run, pagination, failures, the command line and dry run |
| `tests/scheduling/` | the Task Scheduler definition and its wrapper in `scheduling/` (not a source package) |
| `tests/support/` | shared helpers, not tests: the fake page fetcher, the mock db, the synthetic onlinejobs.ph pages |

**Where a test goes:** in the folder of the package whose interface it tests, going
through that interface (not private helpers). Group by module and by what a test
needs, not by "unit" versus "integration". Import helpers as
`from tests.support.<module> import ...`. Shared fixtures (the database engine and
`session`) live in `tests/conftest.py`, so every folder can use them.

**The `db` marker.** Any test that uses the database fixtures (`migrated_engine` or
`session`, directly or through another fixture) is marked `db` automatically by
`tests/conftest.py`; never tag a test by hand. A fixture that asks for one at run
time (`request.getfixturevalue`) names it as its param value, so the conftest still
sees it (see `tests/storage/test_store_contract.py`). Markers are strict, so an unknown
marker is an error.

```sh
uv run pytest -m "not db"   # fast: everything that needs no Postgres, Docker can be stopped
uv run pytest -m db         # only the Postgres-backed tests (start the Compose db first)
uv run pytest               # everything; this is what the check script runs
```

### Evals (future)

Model evals will live in a top-level `evals/` folder, outside `tests/`, scored
against the Eval Set and its Labels by their own runner. pytest doesn't collect
them and they don't run on PRs: they cost money, aren't deterministic and give
scores rather than pass/fail. Code around a model is still tested in its package's
test folder with a fake model.

## CI (GitHub Actions)

`.github/workflows/check.yml` runs the checks listed in `scripts/check.py`, in the
same order, on every pull request, every push to `main` and every manual run
(**Run workflow** in the Actions tab, `workflow_dispatch`), after installing uv,
Python and the locked dependencies (`uv sync --locked`). Its job **Lint, types
and tests** runs on Ubuntu, with each check as its own step so a failure is easy
to find in the log. A manual run from a branch other than `main` runs these
checks but skips **Migrate Supabase**.

The workflow's permissions are read-only (`contents: read`, shared by both
jobs). **Lint, types and tests** uses no secrets: tests use the Compose
Postgres through the default `TEST_DATABASE_URL`, never Supabase, and never
send requests to onlinejobs.ph (the live structure check stays a manual
script). A newer push to a pull request cancels its older, still-running run.

Making the check required before merging is a repository setting, not part of
the workflow: in the repository's branch protection (or ruleset) for `main`,
require the status check **Lint, types and tests**.

### Migrate Supabase

The workflow's second job, **Migrate Supabase**, applies the migrations to
Supabase (ADR 0004). It runs only after **Lint, types and tests** passes, on a
push to `main` or a manual run of the workflow; on a pull request it is
skipped. It runs `alembic current` (the Supabase revision before),
`alembic upgrade head`, then `alembic current` again, so the log shows what
changed. When Supabase is already at head it changes nothing. It never
downgrades and touches nothing but the schema (no Scrape Run, no backup, no
onlinejobs.ph). A failed migration turns the run on `main` red. A newer push
never cancels a migration halfway, and two migrate runs never overlap.

A migrate job that is still queued can be superseded, though: GitHub keeps
only one pending job per concurrency group, so when a newer run's migrate job
joins the queue, the older pending one is cancelled (including one waiting
for reviewer approval). The newer run still upgrades Supabase to head, so a
cancelled **Migrate Supabase** is not a failure.

**Set it up once** (repository **Settings**, **Environments**):

1. **New environment**, named `production`.
2. Under **Environment secrets**, add `DATABASE_URL`: Supabase's **session
   pooler** URL (Supabase dashboard, **Connect**, **Session pooler**), the same
   value as in `.env`: driver prefix `postgresql+psycopg://`, port 5432, user
   `postgres.<project-ref>`. Not the direct connection: that is IPv6-only, and
   GitHub's hosted runners are IPv4-only.
3. Recommended protection: **Deployment branches and tags** limited to `main`
   (see below), and optionally **Required reviewers** (add yourself, so each
   migrate job waits for your approval). Supabase Free has no backups of its
   own (ADR 0003), so a bad migration can't be undone; the daily dump in
   `BACKUP_DIR` is the backup.

Only the migrate job names the `production` Environment, and pull requests
from forks never get secrets. But a pull request from a branch of this
repository could edit the workflow so another job names the Environment; only
limiting the Environment's deployments to `main` (step 3, a repository
setting) stops that.

**Re-run it by hand** (for example after fixing the secret or a network
problem): Actions tab, **Check**, **Run workflow** on `main`. The checks run
first, then the migration. Re-running a failed run from its page works too.

**Writing a migration:** it reaches Supabase as soon as it merges, while the
daily Scrape Run still runs the code already deployed on the PC. So a
migration must work with that code, for example: add a column as nullable (or
with a default) before code writes it, and stop using a column before a later
migration drops it.

## Run a Scrape Run

Against the database in `DATABASE_URL` (migrate it first, see below):

```sh
uv run job-scout --keyword developer
```

After the run it backs up the database (see below), which needs `pg_dump` and
`BACKUP_DIR`; without them the Job Posts are still saved, but the backup fails.
The exit code is 1 if the run stopped `blocked` or `error`, or if the backup failed.

### Try a run by hand

- `--pages N` walks at most the newest N search pages. The usual stop rules still
  apply: a run that catches up earlier stops `caught_up`; one that reaches N stops
  `page_cap`. The 15-page cap stays the outer limit, so N above 15 stops at 15.
- `--dry-run` uses no database and makes no backup (`DATABASE_URL` and
  `BACKUP_DIR` are not needed). Every Search Result counts as unseen, so each Job
  Post on the walked pages has its job page fetched. It writes one JSON file,
  `dry-runs/dry-run-<UTC start>-<keyword>.json` (gitignored, never commit it):
  the run summary (the `scrape_run` fields except the id and database size) and
  every Job Post with the `job_post` fields (except the ids). It needs `--pages`,
  so a forgotten limit can't walk every page.

```sh
uv run job-scout --keyword developer --dry-run --pages 1
```

A dry run is as polite as a real one (same delay, User-Agent, logged out) and a
blocked response still stops it `blocked`; the file then holds what was fetched
so far. The exit code is 1 if it stopped `blocked` or `error` or the file could
not be written. The daily scheduled run uses neither option.

Requests are at least 5 seconds apart plus random extra, with the User-Agent
`job-scout/0.1`. Tests never touch the network: they drive `run_scrape` with a
fake page fetcher and synthetic pages (`tests/support/onlinejobs_pages.py`).

## Daily backup

The daily run is the scraper container, which has `pg_dump` 17 (at least
Supabase's major version; pg_dump refuses a newer server, so a mismatch shows up
as a failed backup). It runs one Scrape Run, then writes
`job-scout-<UTC time>.dump` (pg_dump custom format) into `BACKUP_DIR` from `.env`
(a cloud-synced host folder), and deletes all but the 14 newest dumps. A failed
backup is logged and exits 1; the Job Posts the run saved stay saved, and no old
dump is deleted.

```sh
docker compose run --rm scraper --keyword developer
```

`DATABASE_URL` comes from `.env`, so inside the container it must not point at
`localhost`.

### Restore a dump

Into an empty local Postgres (here a new database in the Compose `db`):

```sh
docker compose up -d --wait db
docker compose exec -T db createdb -U job_scout restore_check
docker compose exec -T db pg_restore -U job_scout --no-owner --no-privileges \
  --exit-on-error --schema=public -d restore_check < path/to/job-scout-<time>.dump
docker compose exec -T db psql -U job_scout -d restore_check -c "select count(*) from job_post"
```

`--schema=public` restores only our tables (Supabase dumps also hold Supabase's
own schemas, which need its roles). Checked once against a local dump; drop the
database afterwards with `dropdb -U job_scout restore_check`.

## Daily schedule

Windows Task Scheduler runs `scheduling/run-daily.ps1` once a day (09:00 local,
or as soon as the PC is on after a missed start). The wrapper starts Docker
Desktop if needed, runs `docker compose run --rm scraper --keyword developer`
in the repo folder, and exits with the scraper's exit code, so a failed run
shows a non-zero **Last Run Result** in the task's history. The task runs only
while you are logged on (Docker Desktop needs your session).

Register it from the repo folder in PowerShell (fills in the repo path):

```powershell
$xml = (Get-Content -Raw scheduling\job-scout-daily.xml).Replace('C:\path\to\job-scout', (Get-Location).Path)
Register-ScheduledTask -TaskName 'Job Scout daily' -Xml $xml
```

Or by hand: replace every `C:\path\to\job-scout` in
`scheduling/job-scout-daily.xml` with the repo folder, then Task Scheduler,
Action, **Import Task...**, pick the file, OK.
Test it with `Start-ScheduledTask -TaskName 'Job Scout daily'`; change the time
on the task's Triggers tab.

## Live structure check

To find out quickly whether onlinejobs.ph changed its page structure, run by hand
(not part of the test suite):

```sh
uv run scripts/check_live_structure.py --keyword developer
```

It fetches one real search page and the job page of its first result (two requests,
5+ seconds apart, logged out), prints each field and whether it was found, and exits
1 if any is missing. It writes nothing to the database and saves no page content.

## Labeling

A **Label** is your own answer for one Job Post, written by hand into the
`label` table (one row per Job Post) to build the Eval Set. The database refuses
values outside the agreed lists, a second Label for the same Job Post, and a
minimum above its maximum (salary or hours).

### Labeling rules

- Label only what the post states. Obvious wording counts ("Sr. Developer" →
  `senior`). Anything not stated stays NULL.
- Tools are lowercased product names (`react`, not `react.js`), never soft skills.
- A post with several roles is labeled for its main role. The others go in `notes`.
- A vague time zone ("US hours") stays NULL, with a line in `notes`.
- Labels are written before seeing any model output.

Salary: a fixed amount goes in both `salary_min` and `salary_max`; an open-ended
one ("₱30k+") in `salary_min` only. `salary_currency` is a three-letter code
(`PHP`, `USD`) and `client_timezone` a standard name (`America/New_York`). Fill
in `would_apply` (and `apply_reason`) in the same sitting.

### Add a Label

The `label` table comes from migration `0002`, which the
[Migrate Supabase](#migrate-supabase) job applies to Supabase.

1. In the Supabase dashboard, open **Table Editor**, then `job_post`, and note the
   `id` of the Job Post you're labeling (not its onlinejobs ID).
2. Open `label`, **Insert**, **Insert row**, and set `job_post_id` to that `id`.
3. Fill in the fields the post states and leave the rest NULL. For
   `tools_required`, `tools_nice_to_have` and `application_steps`, enter an array
   such as `["react", "typescript"]`; leave them as `[]` when the post lists none.
   Leave `id`, `labeled_at` and `updated_at` empty: they fill themselves, and
   `updated_at` moves on every later edit.
4. **Save**. A value outside its list is refused at once; fix it and save again.

## Migrations

Alembic reads `DATABASE_URL` from the environment (it does not read `.env` itself):

```sh
uv run alembic upgrade head
```

Try migrations on local Postgres first; the tests also migrate a fresh local
Postgres to head on every pull request. Supabase is migrated by the
[Migrate Supabase](#migrate-supabase) job after a merge to `main`.

**Fallback, by hand** (if the job can't run, for example GitHub Actions is
down): local Postgres first, then Supabase.

```sh
docker compose up -d --wait db
DATABASE_URL=postgresql+psycopg://job_scout:job_scout@localhost:5432/job_scout uv run alembic upgrade head
DATABASE_URL='<Supabase session pooler URL>' uv run alembic current
DATABASE_URL='<Supabase session pooler URL>' uv run alembic upgrade head
```
