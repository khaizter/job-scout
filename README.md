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
2. In `.env`, set `DATABASE_URL` to Supabase's **session pooler** URL
   (Supabase dashboard, Connect, Session pooler; port 5432, user
   `postgres.<project-ref>`, driver prefix `postgresql+psycopg://`), and
   `BACKUP_DIR` to a cloud-synced folder.
3. Run the migrations on local Postgres first, then on Supabase (see
   [Migrations](#migrations)):
   ```sh
   docker compose up -d --wait db
   DATABASE_URL=postgresql+psycopg://job_scout:job_scout@localhost:5432/job_scout uv run alembic upgrade head
   DATABASE_URL='<Supabase session pooler URL>' uv run alembic upgrade head
   ```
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
| `tests/storage/` | the Postgres Store, the store contract, the migrated test database, backup |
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
same order, on every pull request and every push to `main`, after installing uv,
Python and the locked dependencies (`uv sync --locked`). Its single job, **Lint,
types and tests**, runs on Ubuntu, with each check as its own step so a failure is
easy to find in the log.

It has read-only permissions and uses no secrets: tests use the Compose
Postgres through the default `TEST_DATABASE_URL`, never Supabase, and never
send requests to onlinejobs.ph (the live structure check stays a manual
script). A newer push to a pull request cancels its older, still-running run.

Making the check required before merging is a repository setting, not part of
the workflow: in the repository's branch protection (or ruleset) for `main`,
require the status check **Lint, types and tests**.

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

## Migrations

Alembic reads `DATABASE_URL` from the environment (it does not read `.env` itself):

```sh
uv run alembic upgrade head
```

Try migrations on local Postgres before running them against Supabase.
