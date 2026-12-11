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

Requests are at least 5 seconds apart plus random extra, with the User-Agent
`job-scout/0.1`. Tests never touch the network: they drive `run_scrape` with a
fake page fetcher and synthetic pages (`tests/onlinejobs_pages.py`).

## Migrations

Alembic reads `DATABASE_URL` from the environment (it does not read `.env` itself):

```sh
uv run alembic upgrade head
```

Try migrations on local Postgres before running them against Supabase.
