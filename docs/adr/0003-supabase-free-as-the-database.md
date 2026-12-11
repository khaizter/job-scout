# Supabase Free as the hosted database, with our own daily backups

The pipeline runs on the author's PC, but keeping the only copy of the data there was rejected: past Job Posts disappear from onlinejobs.ph and can't be re-scraped, and Labels are hours of hand work. We use Supabase's Free plan (500 MB, fits years of text-only Job Posts at about 30 a day) for the table editor now and auth/storage when a web UI comes. The Free plan has no backups, so each daily run also writes a `pg_dump` to a cloud-synced folder (last 14 kept). A local Postgres container is used for development and tests only.

## Considered Options

- Local Postgres only: free and simple, but a dead disk loses everything.
- Neon Free: 1 GB and no pausing, but fewer extras. Kept as the fallback if 500 MB gets tight; switching is a `pg_dump` + restore.
