# Scraper container: one Scrape Run, then a pg_dump backup (ADR 0003).
# Run it with: docker compose run --rm scraper [--keyword developer]
FROM python:3.13-slim

# pg_dump must be at least the database's major version (Supabase: Postgres 17).
# Debian ships an older client, so install it from the PostgreSQL apt repository.
ARG PG_MAJOR=17
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates postgresql-common \
    && /usr/share/postgresql-common/pgdg/apt.postgresql.org.sh -y \
    && apt-get install -y --no-install-recommends "postgresql-client-${PG_MAJOR}" \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /uvx /bin/

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project
COPY src ./src
COPY alembic.ini ./
COPY migrations ./migrations
RUN uv sync --locked --no-dev

ENV PATH="/app/.venv/bin:${PATH}" BACKUP_DIR=/backups
ENTRYPOINT ["python", "-m", "job_scout"]
