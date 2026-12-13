"""Storage: everything about Postgres, and no scraping.

Owns the ORM models, the database connection from the environment, every read and
write of Job Posts and Scrape Runs, and the daily backup.

Must never import from `scrape_run`, and never from `scraping` except the parsed
data types it saves. No HTTP or HTML here.
"""

from storage.models import StopReason, is_failure
from storage.store import (
    NotRecorded,
    PostgresStore,
    RecordedInDatabase,
    RecordedInFile,
    RunOutcome,
    RunRecorded,
    ScrapedJobPost,
    Store,
    open_postgres_store,
    started,
)

__all__ = [
    "NotRecorded",
    "PostgresStore",
    "RecordedInDatabase",
    "RecordedInFile",
    "RunOutcome",
    "RunRecorded",
    "ScrapedJobPost",
    "StopReason",
    "Store",
    "is_failure",
    "open_postgres_store",
    "started",
]
