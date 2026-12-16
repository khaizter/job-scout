# Production migrations run from CI on merge

Merging a migration to `main` used to change nothing on Supabase: the Check workflow only ran lint, types and tests, and the daily Scrape Run only scrapes. Supabase stayed on the old schema until the author remembered to run `alembic upgrade head` by hand, so the next daily Scrape Run could fail, or a new table (such as `label`) was missing from the table editor. Now the Check workflow has a second job, **Migrate Supabase**, that runs `alembic upgrade head` against Supabase after **Lint, types and tests** passes on a push to `main` (or a manual run on `main`). It never downgrades and touches nothing but the schema. Every migration has still been applied to a fresh local Postgres by the tests first (ADR 0003, local first).

The cost is a production credential in GitHub: the Supabase session pooler URL (its form is in the README, Migrate Supabase) is a secret in a GitHub Environment (`production`) that only the migrate job names. Pull requests from forks never get secrets, but a pull request from a branch of this repository could edit the workflow to name the Environment, so limiting the Environment's deployments to `main` is recommended (a repository setting, like the required check). Supabase Free has no backups of its own (ADR 0003), so a bad migration on merge is a one-way door; the Environment can require the author's approval if that gate is wanted. A migration must also work with the daily Scrape Run code that is already deployed, since it reaches Supabase as soon as it merges.

## Considered Options

- Migrate at the start of each daily Scrape Run: keeps the credential off GitHub, but the schema still lags `main` for up to a day, a failed migration shows up as a failed Scrape Run, and the scraper would migrate the schema as well as scrape.
- Keep it manual: no credential in GitHub, but it is the forgetting that caused the problem.
