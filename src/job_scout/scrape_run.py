"""Scrape Run: the entry point that walks search pages and saves new Job Posts."""

import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from job_scout.fetcher import Blocked, CarefulPageFetcher, FetchFailed, PageFetcher
from job_scout.onlinejobs import (
    RESULTS_PER_PAGE,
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


class _Stop(Exception):
    def __init__(self, reason: StopReason, detail: str | None = None) -> None:
        super().__init__(detail or reason)
        self.reason: StopReason = reason
        self.detail = detail


def run_scrape(
    keyword: str,
    fetcher: PageFetcher,
    session: Session,
    *,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    sleep: Callable[[float], None] = time.sleep,
) -> ScrapeRunSummary:
    """Run one Scrape Run for `keyword` and record it.

    Each new Job Post is committed as soon as it is saved, so posts saved before
    a stop stay saved. The Scrape Run record is always finished, whatever happens.
    A timeout or 5xx is retried with backoff (`sleep` waits); a page that still
    fails is skipped. A 403, 429 or captcha stops the run as `blocked`.
    """
    fetcher = CarefulPageFetcher(fetcher, sleep=sleep)
    run = ScrapeRun(
        keyword=keyword,
        started_at=clock(),
        search_pages_fetched=0,
        job_posts_fetched=0,
        new_job_posts_saved=0,
    )
    session.add(run)
    session.commit()

    stop_reason: StopReason
    try:
        stop_reason = _walk_search_pages(keyword, fetcher, session, run, clock)
    except _Stop as stop:
        session.rollback()
        stop_reason = stop.reason
        run.error_detail = stop.detail
    except Exception as error:
        session.rollback()
        stop_reason = "error"
        run.error_detail = f"{type(error).__name__}: {error}"

    run.stop_reason = stop_reason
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


def _walk_search_pages(
    keyword: str,
    fetcher: PageFetcher,
    session: Session,
    run: ScrapeRun,
    clock: Callable[[], datetime],
) -> StopReason:
    """Walk the search pages from the newest until a stop rule says to stop."""
    for page_number in range(SEARCH_PAGE_CAP):
        offset = page_number * RESULTS_PER_PAGE
        unseen = _scrape_search_page(keyword, offset, fetcher, session, run, clock)
        if unseen == 0:
            return "caught_up"  # Every Search Result already saved, or the pages ran out.
    return "page_cap"


def _scrape_search_page(
    keyword: str,
    offset: int,
    fetcher: PageFetcher,
    session: Session,
    run: ScrapeRun,
    clock: Callable[[], datetime],
) -> int:
    """Fetch one search page, save its unseen Job Posts, and return how many were unseen."""
    url = search_page_url(keyword, offset)
    result = fetcher.fetch(url)
    if isinstance(result, Blocked):
        raise _Stop("blocked", f"{url}: {result.reason}")
    if isinstance(result, FetchFailed):
        raise _Stop("error", f"{url}: {result.reason}")
    run.search_pages_fetched += 1
    session.commit()

    search_results = parse_search_page(result.html)
    already_saved = saved_onlinejobs_ids(session, (r.onlinejobs_id for r in search_results))
    unseen = 0
    for search_result in search_results:
        if search_result.onlinejobs_id not in already_saved:
            unseen += 1
            _save_job_post(search_result, fetcher, session, run, clock)
            already_saved.add(search_result.onlinejobs_id)
    return unseen


def _save_job_post(
    search_result: SearchResult,
    fetcher: PageFetcher,
    session: Session,
    run: ScrapeRun,
    clock: Callable[[], datetime],
) -> None:
    result = fetcher.fetch(search_result.url)
    if isinstance(result, Blocked):
        raise _Stop("blocked", f"{search_result.url}: {result.reason}")
    if isinstance(result, FetchFailed):
        return  # Transient failure: skip this Job Post; a later run will find it again.
    run.job_posts_fetched += 1
    job = parse_job_page(result.html)
    session.add(
        JobPost(
            onlinejobs_id=search_result.onlinejobs_id,
            url=search_result.url,
            title=search_result.title,
            posted_at=search_result.posted_at,
            updated_at=job.updated_at,
            type_of_work=job.type_of_work,
            wage_text=job.wage_text,
            hours_per_week_text=job.hours_per_week_text,
            description_markdown=job.description_markdown,
            scraped_at=clock(),
            first_scrape_run_id=run.id,
        )
    )
    run.new_job_posts_saved += 1
    session.commit()
