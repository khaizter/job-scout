"""Storage: everything about Postgres, and no scraping.

Owns the ORM models, the database connection from the environment, every read and
write of Job Posts and Scrape Runs, and the daily backup.

Must never import from `scrape_run`, and never from `scraping` except the parsed
data types it saves. No HTTP or HTML here.
"""

from storage.store import (
    PostgresStore,
    RunOutcome,
    RunRecorded,
    ScrapedJobPost,
    Store,
    open_postgres_store,
)

__all__ = [
    "PostgresStore",
    "RunOutcome",
    "RunRecorded",
    "ScrapedJobPost",
    "Store",
    "open_postgres_store",
]
