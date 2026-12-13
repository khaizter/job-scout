"""Scraper: one Scrape Run's walk over onlinejobs.ph, with its fetch bookkeeping.

The Scraper wraps the given `PageFetcher` in `CarefulPageFetcher` itself, so retries,
backoff and captcha detection can't be forgotten. It paginates, counts what it
fetched and notes what it skipped; it never knows what is saved, so the caller ends
pagination by no longer asking for pages.
"""

import time
from collections.abc import Callable, Iterator
from typing import Literal

from scraping.fetcher import Blocked, CarefulPageFetcher, FetchFailed, PageFetcher
from scraping.onlinejobs import (
    RESULTS_PER_PAGE,
    JobPage,
    ParseError,
    SearchResult,
    parse_job_page,
    parse_search_page,
    search_page_url,
)


class SiteBlocked(Exception):
    """The site refused us (403, 429 or a captcha page); the Scrape Run must stop."""


class Scraper:
    """Fetches search pages and job pages for one Scrape Run, and counts what it fetched."""

    def __init__(
        self, fetcher: PageFetcher, *, sleep: Callable[[float], None] = time.sleep
    ) -> None:
        self._fetcher = CarefulPageFetcher(fetcher, sleep=sleep)
        self._search_pages_fetched = 0
        self._job_pages_fetched = 0
        self._skip_notes: list[str] = []

    @property
    def search_pages_fetched(self) -> int:
        return self._search_pages_fetched

    @property
    def job_pages_fetched(self) -> int:
        return self._job_pages_fetched

    @property
    def skip_notes(self) -> list[str]:
        return list(self._skip_notes)

    def search_pages(self, keyword: str, page_limit: int) -> Iterator[list[SearchResult]]:
        """Yield each fetched search page's Search Results, newest first.

        At most `page_limit` search pages are tried. One that fails to fetch uses up a
        page of the limit, is noted and isn't yielded. A page with no Search Results is
        yielded empty, so the caller can see the pages have run out.

        Raises SiteBlocked if the site blocked us, and ParseError if a search page
        does not parse.
        """
        for page_number in range(page_limit):
            html = self._fetch(search_page_url(keyword, page_number * RESULTS_PER_PAGE))
            if html is None:
                continue
            self._search_pages_fetched += 1
            yield parse_search_page(html)

    def job_page(self, search_result: SearchResult) -> JobPage | Literal["skipped"]:
        """Fetch and parse `search_result`'s job page.

        Returns "skipped" if it failed to fetch or parse, with the reason in `skip_notes`.
        Raises SiteBlocked if the site blocked us.
        """
        html = self._fetch(search_result.url)
        if html is None:
            return "skipped"
        self._job_pages_fetched += 1  # Counted even if the page then fails to parse.
        try:
            return parse_job_page(html)
        except ParseError as error:
            # One odd job page doesn't stop the run; a search page that won't parse does.
            self._skip_notes.append(f"skipped {search_result.url}: ParseError: {error}")
            return "skipped"

    def _fetch(self, url: str) -> str | None:
        result = self._fetcher.fetch(url)
        if isinstance(result, Blocked):
            raise SiteBlocked(f"{url}: {result.reason}")
        if isinstance(result, FetchFailed):
            self._skip_notes.append(f"skipped {url}: {result.reason}")
            return None
        return result.html
