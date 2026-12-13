"""Scrape Run: the entry point that walks search pages and saves new Job Posts.

`run_scrape` walks the site through a `Scraper` and records into whatever `Store` it
is given: Postgres for a real run, the dry-run file for a dry run, the mock db in tests.
It owns the stop rules; it holds no SQL, HTTP or HTML.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from scraping.fetcher import PageFetcher
from scraping.onlinejobs import SearchResult
from scraping.scraper import Scraper, SiteBlocked
from storage import (
    NotRecorded,
    RecordedInDatabase,
    RecordedInFile,
    RunOutcome,
    RunRecorded,
    ScrapedJobPost,
    StopReason,
    Store,
    is_failure,
)

SEARCH_PAGE_CAP = 15
"""A Scrape Run fetches at most this many search pages, then stops `page_cap`."""


@dataclass(frozen=True)
class ScrapeRunSummary:
    """What a finished Scrape Run did, and where it was recorded."""

    keyword: str
    outcome: RunOutcome
    recorded: RunRecorded

    @property
    def scrape_run_id(self) -> int | None:
        """The `scrape_run` row's id; None if it was not recorded in the database (a dry run)."""
        recorded = self.recorded
        return recorded.scrape_run_id if isinstance(recorded, RecordedInDatabase) else None

    @property
    def dry_run_file(self) -> Path | None:
        """The JSON file a dry run wrote; None if it is not a dry run or the file failed."""
        return self.recorded.path if isinstance(self.recorded, RecordedInFile) else None

    @property
    def error_detail(self) -> str | None:
        """The run's error detail, plus why it could not be recorded, if it could not."""
        not_recorded = self.recorded.reason if isinstance(self.recorded, NotRecorded) else None
        return _joined([self.outcome.error_detail, not_recorded])

    @property
    def failed(self) -> bool:
        """It stopped `blocked` or `error`, or it could not be recorded."""
        return is_failure(self.outcome.stop_reason) or isinstance(self.recorded, NotRecorded)


def run_scrape(
    keyword: str,
    fetcher: PageFetcher,
    store: Store,
    *,
    page_limit: int = SEARCH_PAGE_CAP,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    sleep: Callable[[float], None] = time.sleep,
) -> ScrapeRunSummary:
    """Run one Scrape Run for `keyword` and record it in `store`.

    The run walks at most `page_limit` search pages (never more than SEARCH_PAGE_CAP),
    then stops `page_cap`; it stops `caught_up` at a search page with no unseen Search
    Results. Each Job Post's job page is fetched at most once per run.

    Each new Job Post is kept as soon as it is saved, so posts saved before a stop stay
    saved. The Scrape Run is always finished in `store`, whatever happens.
    A timeout or 5xx is retried with backoff (`sleep` waits); a page that still
    fails, any other failed fetch, and a job page that does not parse are skipped,
    and each skip is noted in `error_detail`. A 403, 429 or captcha stops the run
    as `blocked`; anything else that goes wrong (a search page that does not parse,
    included) stops it as `error`.
    """
    scraper = Scraper(fetcher, sleep=sleep)
    started_at = clock()
    store.start_run(keyword, started_at)
    walk = _Walk(keyword, scraper, store, clock)
    stop_detail: str | None = None
    stop_reason: StopReason
    try:
        stop_reason = walk.until_stopped(min(page_limit, SEARCH_PAGE_CAP))
    except SiteBlocked as blocked:
        stop_reason = "blocked"
        stop_detail = str(blocked)
    except Exception as error:
        stop_reason = "error"
        stop_detail = f"{type(error).__name__}: {error}"

    outcome = RunOutcome(
        stop_reason=stop_reason,
        search_pages_fetched=scraper.search_pages_fetched,
        job_posts_fetched=scraper.job_pages_fetched,
        new_job_posts_saved=walk.new_job_posts_saved,
        error_detail=_joined([*scraper.skip_notes, stop_detail]),
        started_at=started_at,
        finished_at=clock(),
    )
    return ScrapeRunSummary(keyword, outcome, store.finish_run(outcome))


def _joined(details: list[str | None]) -> str | None:
    """The details that are there, joined with "; ", or None if there are none."""
    return "; ".join(filter(None, details)) or None


class _Walk:
    """One Scrape Run's walk over the search pages, saving the unseen Job Posts."""

    def __init__(
        self, keyword: str, scraper: Scraper, store: Store, clock: Callable[[], datetime]
    ) -> None:
        self._keyword = keyword
        self._scraper = scraper
        self._store = store
        self._clock = clock
        self._job_pages_asked: set[int] = set()
        self.new_job_posts_saved = 0

    def until_stopped(self, page_cap: int) -> StopReason:
        """Walk the search pages from the newest until a stop rule says to stop."""
        for search_results in self._scraper.search_pages(self._keyword, page_cap):
            already_saved = self._store.already_saved(r.onlinejobs_id for r in search_results)
            unseen = [r for r in search_results if r.onlinejobs_id not in already_saved]
            if not unseen:
                return "caught_up"  # Every Search Result already saved, or the pages ran out.
            for search_result in unseen:
                self._save_job_post(search_result)
        return "page_cap"

    def _save_job_post(self, search_result: SearchResult) -> None:
        if search_result.onlinejobs_id in self._job_pages_asked:
            return  # Already fetched this run (it shows on two search pages).
        self._job_pages_asked.add(search_result.onlinejobs_id)
        job_page = self._scraper.job_page(search_result)
        if job_page == "skipped":
            return  # Noted by the scraper; a later run will find this Job Post again.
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
        self.new_job_posts_saved += 1
