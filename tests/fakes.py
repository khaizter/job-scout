"""Test doubles for the page fetcher seam."""

from job_scout.fetcher import FetchResult, Page


class FakePageFetcher:
    """Serves canned HTML by URL and records every URL asked for. Never touches the network."""

    def __init__(self, pages: dict[str, str]) -> None:
        self.pages = pages
        self.requested: list[str] = []

    def fetch(self, url: str) -> FetchResult:
        self.requested.append(url)
        if url not in self.pages:
            raise AssertionError(f"unexpected fetch: {url}")
        return Page(html=self.pages[url])
