"""The mock db: an in-memory Store, so Scrape Run tests need no Postgres."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from storage import RecordedInDatabase, RunOutcome, RunRecorded, ScrapedJobPost, started

DATABASE_SIZE_BYTES = 8_000_000
"""The database size the mock db always reports."""


@dataclass
class MockScrapeRun:
    """A Scrape Run as the mock db recorded it: what `scrape_run` would hold."""

    id: int
    keyword: str
    started_at: datetime
    outcome: RunOutcome | None = None
    database_size_bytes: int | None = None


@dataclass(frozen=True)
class MockJobPost:
    """A Job Post as the mock db saved it, with the run that first saved it."""

    post: ScrapedJobPost
    first_scrape_run_id: int


class MockDb:
    """Holds Scrape Runs and Job Posts in memory. One mock db can serve run after run.

    It reports as saved exactly the Job Posts it holds, and every save is kept at once.
    """

    def __init__(self) -> None:
        self.scrape_runs: list[MockScrapeRun] = []
        self.job_posts: list[MockJobPost] = []

    def start_run(self, keyword: str, started_at: datetime) -> None:
        self.scrape_runs.append(
            MockScrapeRun(id=len(self.scrape_runs) + 1, keyword=keyword, started_at=started_at)
        )

    def already_saved(self, onlinejobs_ids: Iterable[int]) -> set[int]:
        saved = {job_post.post.onlinejobs_id for job_post in self.job_posts}
        return saved.intersection(onlinejobs_ids)

    def save(self, post: ScrapedJobPost) -> None:
        if post.onlinejobs_id in self.already_saved([post.onlinejobs_id]):
            raise ValueError(f"Job Post {post.onlinejobs_id} is already saved")
        self.job_posts.append(MockJobPost(post, first_scrape_run_id=self._current().id))

    def finish_run(self, outcome: RunOutcome) -> RunRecorded:
        run = self._current()
        run.outcome = outcome
        run.database_size_bytes = DATABASE_SIZE_BYTES
        return RecordedInDatabase(run.id)

    def _current(self) -> MockScrapeRun:
        unfinished = self.scrape_runs[-1] if self.scrape_runs else None
        return started(unfinished if unfinished and unfinished.outcome is None else None)
