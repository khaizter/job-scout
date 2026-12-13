"""The Store: where a Scrape Run records itself and the Job Posts it saves.

`Store` is the interface; `PostgresStore` is the real adapter. Callers never see a
session, a commit or a rollback.
"""

from collections.abc import Generator, Iterable
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel
from sqlalchemy.orm import Session

from storage.database import create_engine_from_env
from storage.models import (
    JobPost,
    ScrapeRun,
    StopReason,
    database_size_bytes,
    saved_onlinejobs_ids,
)


class ScrapedJobPost(BaseModel):
    """A Job Post as a Scrape Run scraped it: the fields `job_post` stores, minus its ids."""

    onlinejobs_id: int
    url: str
    title: str
    posted_at: datetime | None
    updated_at: date | None
    type_of_work: str | None
    wage_text: str | None
    hours_per_week_text: str | None
    description_markdown: str
    scraped_at: datetime


@dataclass(frozen=True)
class RunOutcome:
    """How a Scrape Run went: why it stopped, what it counted, and when it started and finished."""

    stop_reason: StopReason
    search_pages_fetched: int
    job_posts_fetched: int
    new_job_posts_saved: int
    error_detail: str | None
    started_at: datetime
    finished_at: datetime


@dataclass(frozen=True)
class RecordedInDatabase:
    """The finished Scrape Run is the `scrape_run` row with this id."""

    scrape_run_id: int


@dataclass(frozen=True)
class RecordedInFile:
    """The finished Scrape Run was written to this file (a dry run)."""

    path: Path


@dataclass(frozen=True)
class NotRecorded:
    """The finished Scrape Run could not be recorded; the run then counts as failed."""

    reason: str


type RunRecorded = RecordedInDatabase | RecordedInFile | NotRecorded
"""Where a finished Scrape Run was recorded, or why it could not be."""


def started[T](run: T | None) -> T:
    """The run a Store adapter started, or an error if `start_run` was not called first."""
    if run is None:
        raise RuntimeError("start_run first")
    return run


class Store(Protocol):
    """Where one Scrape Run records itself and keeps the Job Posts it saves.

    A Store serves one run: `start_run`, then any number of `already_saved` and
    `save`, then `finish_run`.
    """

    def start_run(self, keyword: str, started_at: datetime) -> None:
        """Begin recording a Scrape Run for `keyword`, started at `started_at`."""
        ...

    def already_saved(self, onlinejobs_ids: Iterable[int]) -> set[int]:
        """Which of these onlinejobs IDs are already saved (by any run, this one included)."""
        ...

    def save(self, post: ScrapedJobPost) -> None:
        """Save one Job Post, kept at once: a later stop does not lose it."""
        ...

    def finish_run(self, outcome: RunOutcome) -> RunRecorded:
        """Record how the run went (`outcome`), after dropping anything not yet kept."""
        ...


class PostgresStore:
    """The Store in Postgres, over a SQLAlchemy session. Owns every commit and rollback."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._run: ScrapeRun | None = None

    def start_run(self, keyword: str, started_at: datetime) -> None:
        self._run = ScrapeRun(
            keyword=keyword,
            started_at=started_at,
            search_pages_fetched=0,
            job_posts_fetched=0,
            new_job_posts_saved=0,
        )
        self._session.add(self._run)
        self._session.commit()

    def already_saved(self, onlinejobs_ids: Iterable[int]) -> set[int]:
        return saved_onlinejobs_ids(self._session, onlinejobs_ids)

    def save(self, post: ScrapedJobPost) -> None:
        run = started(self._run)
        self._session.add(JobPost(**post.model_dump(), first_scrape_run_id=run.id))
        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            raise

    def finish_run(self, outcome: RunOutcome) -> RunRecorded:
        run = started(self._run)
        self._session.rollback()
        for column, value in asdict(outcome).items():  # RunOutcome's fields are columns.
            setattr(run, column, value)
        run.database_size_bytes = database_size_bytes(self._session)
        self._session.commit()
        return RecordedInDatabase(run.id)


@contextmanager
def open_postgres_store() -> Generator[PostgresStore]:
    """A PostgresStore on DATABASE_URL's database; closed afterwards."""
    engine = create_engine_from_env()
    try:
        with Session(engine) as session:
            yield PostgresStore(session)
    finally:
        engine.dispose()
