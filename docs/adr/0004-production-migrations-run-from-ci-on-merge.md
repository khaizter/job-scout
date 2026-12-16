# Production migrations run from CI on merge

Merging a migration to `main` used to change nothing on Supabase: the Check workflow only ran lint, types and tests, and the daily Scrape Run only scrapes. Supabase stayed on the old schema until the author remembered to run `alembic upgrade head` by hand, so the next daily Scrape Run could fail, or a new table (such as `label`) was missing from the table editor. Now the Check workflow has a second job, **Migrate Supabase**, that runs `alembic upgrade head` against Supabase after **Lint, types and tests** passes on a push to `main` (or a manual run). It never downgrades and touches nothing but the schema. Every migration has still been applied to a fresh local Postgres by the tests first (ADR 0003, local first).

The cost is a production credential in GitHub: the Supabase session pooler URL is a secret in a GitHub Environment (`production`) that only the migrate job names, so pull request checks, and code from forks, can't read it. Supabase Free has no backups of its own (ADR 0003), so a bad migration on merge is a one-way door; the Environment can require the author's approval if that gate is wanted. A migration must also work with the daily Scrape Run code that is already deployed, since it reaches Supabase as soon as it merges.

## Considered Options

- Migrate at the start of each daily Scrape Run: keeps the credential off GitHub, but the schema still lags `main` for up to a day, a failed migration shows up as a failed Scrape Run, and the scraper gains a second job.
- Keep it manual: no credential in GitHub, but it is the forgetting that caused the problem.
