# Job Scout

Daily pipeline that saves onlinejobs.ph **Job Posts** (see `GLOSSARY.md`, `docs/adr/`).

## Setup

Needs [uv](https://docs.astral.sh/uv/) and Docker.

```sh
cp .env.example .env   # then fill in the values
uv sync
```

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

## Run a Scrape Run

Against the database in `DATABASE_URL` (migrate it first, see below):

```sh
uv run python -m job_scout --keyword developer
```

After the run it backs up the database (see below); pass `--no-backup` to skip
that, e.g. on a machine without `pg_dump`. The exit code is 1 if the run stopped
`blocked` or `error`, or if the backup failed.

Requests are at least 5 seconds apart plus random extra, with the User-Agent
`job-scout/0.1`. Tests never touch the network: they drive `run_scrape` with a
fake page fetcher and synthetic pages (`tests/onlinejobs_pages.py`).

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
`localhost`. Backup only, without a Scrape Run:

```sh
docker compose run --rm --entrypoint python scraper -m job_scout.backup
```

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
