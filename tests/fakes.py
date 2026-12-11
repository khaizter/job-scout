"""Test doubles for the page fetcher seam."""

from collections.abc import Sequence

from job_scout.fetcher import FetchResult, Page

type FakeResponse = str | FetchResult
"""HTML (served as a `Page`) or a fetch result such as `Blocked` or `FetchFailed`."""


class FakePageFetcher:
    """Serves canned responses by URL and records every URL asked for. Never touches the network.

    A URL maps to one response, served every time, or to a list of responses served
    one per request, in order (e.g. a timeout, then the page).
    """

    def __init__(self, pages: dict[str, FakeResponse | Sequence[FakeResponse]]) -> None:
        self._queues: dict[str, list[FakeResponse]] = {}
        self._fixed: dict[str, FakeResponse] = {}
        for url, response in pages.items():
            if isinstance(response, str) or not isinstance(response, Sequence):
                self._fixed[url] = response
            else:
                self._queues[url] = list(response)
        self.requested: list[str] = []

    def fetch(self, url: str) -> FetchResult:
        self.requested.append(url)
        if self._queues.get(url):
            response = self._queues[url].pop(0)
        elif url in self._fixed:
            response = self._fixed[url]
        else:
            raise AssertionError(f"unexpected fetch: {url}")
        return Page(html=response) if isinstance(response, str) else response
