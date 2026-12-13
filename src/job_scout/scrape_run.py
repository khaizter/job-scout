"""Scrape Run: the entry point that walks search pages and saves new Job Posts.

`run_scrape` saves into the database; `dry_run_scrape` walks the same way with no
database and returns what it fetched.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Protocol

from pydantic import BaseModel
from sqlalchemy.orm import Session

from job_scout.fetcher import Blocked, CarefulPageFetcher, FetchFailed, PageFetcher
from job_scout.onlinejobs import (
    RESULTS_PER_PAGE,
    ParseError,
    SearchResult,
    parse_job_page,
    parse_search_page,
    search_page_url,
)
from job_scout.storage import (
    JobPost,
    ScrapeRun,
    StopReason,
    database_size_bytes,
    saved_onlinejobs_ids,
)

SEARCH_PAGE_CAP = 15
"""A Scrape Run fetches at most this many search pages, then stops `page_cap`."""


@dataclass(frozen=True)
class ScrapeRunSummary:
    """What a finished Scrape Run recorded."""

    scrape_run_id: int
    keyword: str
    stop_reason: StopReason
    search_pages_fetched: int
    job_posts_fetched: int
    new_job_posts_saved: int
    error_detail: str | None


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


class DryRunSummary(BaseModel):
    """What a dry run would have recorded in `scrape_run` (no id, no database size)."""

    keyword: str
    started_at: datetime
    finished_at: datetime
    search_pages_fetched: int
    job_posts_fetched: int
    new_job_posts_saved: int
    stop_reason: StopReason
    error_detail: str | None


class DryRun(BaseModel):
    """A finished dry run: its summary and every Job Post it fetched and parsed."""

    scrape_run: DryRunSummary
    job_posts: list[ScrapedJobPost]


class _Stop(Exception):
    def __init__(self, reason: StopReason, detail: str | None = None) -> None:
        super().__init__(detail or reason)
        self.reason: StopReason = reason
        self.detail = detail


class _Store(Protocol):
    """Where a Scrape Run's walk keeps its counts and the Job Posts it saves."""

    def already_saved(self, onlinejobs_ids: list[int]) -> set[int]: ...
    def count_search_page(self) -> None: ...
    def count_job_page(self) -> None: ...
    def save(self, post: ScrapedJobPost) -> None: ...
    def abandon(self) -> None:
        """Drop anything not yet kept, after the walk stopped part way."""
        ...


def run_scrape(
    keyword: str,
    fetcher: PageFetcher,
    session: Session,
    *,
    page_limit: int = SEARCH_PAGE_CAP,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    sleep: Callable[[float], None] = time.sleep,
) -> ScrapeRunSummary:
    """Run one Scrape Run for `keyword` and record it.

    The run walks at most `page_limit` search pages (never more than SEARCH_PAGE_CAP),
    then stops `page_cap`.

    Each new Job Post is committed as soon as it is saved, so posts saved before
    a stop stay saved. The Scrape Run record is always finished, whatever happens.
    A timeout or 5xx is retried with backoff (`sleep` waits); a page that still
    fails, any other failed fetch, and a job page that does not parse are skipped,
    and each skip is noted in `error_detail`. A 403, 429 or captcha stops the run
    as `blocked`; a search page that does not parse stops it as `error`.
    """
    run = ScrapeRun(
        keyword=keyword,
        started_at=clock(),
        search_pages_fetched=0,
        job_posts_fetched=0,
        new_job_posts_saved=0,
    )
    session.add(run)
    session.commit()

    store = _DatabaseStore(session, run)
    stop_reason, error_detail = _walk(keyword, fetcher, store, page_limit, clock, sleep)

    run.stop_reason = stop_reason
    run.error_detail = error_detail
    run.finished_at = clock()
    run.database_size_bytes = database_size_bytes(session)
    session.commit()
    return ScrapeRunSummary(
        scrape_run_id=run.id,
        keyword=keyword,
        stop_reason=stop_reason,
        search_pages_fetched=run.search_pages_fetched,
        job_posts_fetched=run.job_posts_fetched,
        new_job_posts_saved=run.new_job_posts_saved,
        error_detail=run.error_detail,
    )


def dry_run_scrape(
    keyword: str,
    fetcher: PageFetcher,
    *,
    page_limit: int,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    sleep: Callable[[float], None] = time.sleep,
) -> DryRun:
    """Walk the search pages like `run_scrape`, with no database, and return what was fetched.

    Every Search Result counts as unseen, so each Job Post on the walked pages has its
    job page fetched (once, even if it shows on two pages). Fetching, retries and the
    stop rules are the same as a real run's; a blocked run returns what it fetched so far.
    """
    started_at = clock()
    store = _InMemoryStore()
    stop_reason, error_detail = _walk(keyword, fetcher, store, page_limit, clock, sleep)
    return DryRun(
        scrape_run=DryRunSummary(
            keyword=keyword,
            started_at=started_at,
            finished_at=clock(),
            search_pages_fetched=store.search_pages_fetched,
            job_posts_fetched=store.job_posts_fetched,
            new_job_posts_saved=len(store.job_posts),
            stop_reason=stop_reason,
            error_detail=error_detail,
        ),
        job_posts=store.job_posts,
    )


def _walk(
    keyword: str,
    fetcher: PageFetcher,
    store: _Store,
    page_limit: int,
    clock: Callable[[], datetime],
    sleep: Callable[[float], None],
) -> tuple[StopReason, str | None]:
    """Walk the search pages into `store`; return why the walk stopped and what it skipped."""
    walk = _SearchPageWalk(keyword, CarefulPageFetcher(fetcher, sleep=sleep), store, clock)
    stop_reason: StopReason
    try:
        stop_reason = walk.walk(min(page_limit, SEARCH_PAGE_CAP))
    except _Stop as stop:
        store.abandon()
        stop_reason = stop.reason
        walk.note(stop.detail)
    except Exception as error:
        store.abandon()
        stop_reason = "error"
        walk.note(f"{type(error).__name__}: {error}")
    return stop_reason, walk.error_detail()


class _DatabaseStore:
    """Commits each count and each Job Post at once, so they survive a stop."""

    def __init__(self, session: Session, run: ScrapeRun) -> None:
        self._session = session
        self._run = run

    def already_saved(self, onlinejobs_ids: list[int]) -> set[int]:
        return saved_onlinejobs_ids(self._session, onlinejobs_ids)

    def count_search_page(self) -> None:
        self._run.search_pages_fetched += 1
        self._session.commit()

    def count_job_page(self) -> None:
        self._run.job_posts_fetched += 1
        self._session.commit()  # Counted even if the run stops before the post is saved.

    def save(self, post: ScrapedJobPost) -> None:
        self._session.add(JobPost(**post.model_dump(), first_scrape_run_id=self._run.id))
        self._run.new_job_posts_saved += 1
        self._session.commit()

    def abandon(self) -> None:
        self._session.rollback()


class _InMemoryStore:
    """A dry run's store: nothing counts as saved before the run, and nothing is lost."""

    def __init__(self) -> None:
        self.search_pages_fetched = 0
        self.job_posts_fetched = 0
        self.job_posts: list[ScrapedJobPost] = []

    def already_saved(self, onlinejobs_ids: list[int]) -> set[int]:
        return set()

    def count_search_page(self) -> None:
        self.search_pages_fetched += 1

    def count_job_page(self) -> None:
        self.job_posts_fetched += 1

    def save(self, post: ScrapedJobPost) -> None:
        self.job_posts.append(post)

    def abandon(self) -> None:
        pass


class _SearchPageWalk:
    """One Scrape Run's walk over the search pages: what it needs, and what it skipped."""

    def __init__(
        self,
        keyword: str,
        fetcher: PageFetcher,
        store: _Store,
        clock: Callable[[], datetime],
    ) -> None:
        self._keyword = keyword
        self._fetcher = fetcher
        self._store = store
        self._clock = clock
        self._notes: list[str] = []
        self._saved_this_run: set[int] = set()

    def note(self, detail: str | None) -> None:
        """Record why a page was skipped or the run stopped, for `error_detail`."""
        if detail:
            self._notes.append(detail)

    def error_detail(self) -> str | None:
        return "; ".join(self._notes) or None

    def walk(self, page_cap: int) -> StopReason:
        """Walk the search pages from the newest until a stop rule says to stop."""
        for page_number in range(page_cap):
            unseen = self._scrape_search_page(page_number * RESULTS_PER_PAGE)
            if unseen == 0:
                return "caught_up"  # Every Search Result already saved, or the pages ran out.
        return "page_cap"

    def _fetch(self, url: str) -> str | None:
        """The page's HTML, or None if it was skipped. Raises _Stop if the site blocked us."""
        result = self._fetcher.fetch(url)
        if isinstance(result, Blocked):
            raise _Stop("blocked", f"{url}: {result.reason}")
        if isinstance(result, FetchFailed):
            self.note(f"skipped {url}: {result.reason}")
            return None
        return result.html

    def _scrape_search_page(self, offset: int) -> int | None:
        """Fetch one search page and save its unseen Job Posts.

        Return how many were unseen, or None if the page was skipped (which says
        nothing about whether the run has caught up).
        """
        html = self._fetch(search_page_url(self._keyword, offset))
        if html is None:
            return None
        self._store.count_search_page()

        search_results = parse_search_page(html)
        already_saved = self._store.already_saved([r.onlinejobs_id for r in search_results])
        unseen = 0
        for search_result in search_results:
            if search_result.onlinejobs_id not in already_saved:
                unseen += 1
                if search_result.onlinejobs_id not in self._saved_this_run:
                    self._save_job_post(search_result)
                already_saved.add(search_result.onlinejobs_id)
        return unseen

    def _save_job_post(self, search_result: SearchResult) -> None:
        html = self._fetch(search_result.url)
        if html is None:
            return  # Skipped; a later run will find this Job Post again.
        self._store.count_job_page()
        try:
            job_page = parse_job_page(html)
        except ParseError as error:
            # One odd job page doesn't kill the run; a search page that won't parse does.
            self.note(f"skipped {search_result.url}: ParseError: {error}")
            return
        self._store.save(
            ScrapedJobPost(
                onlinejobs_id=search_result.onlinejobs_id,
                url=search_result.url,
                title=search_result.title,
                posted_at=search_result.posted_at,
                updated_at=job_page.updated_at,
                type_of_work=job_page.type_of_work,
                wage_text=job_page.wage_text,
                hours_per_week_text=job_page.hours_per_week_text,
                description_markdown=job_page.description_markdown,
                scraped_at=self._clock(),
            )
        )
        self._saved_this_run.add(search_result.onlinejobs_id)
