"""Page fetcher: given a URL, return its HTML or a typed failure.

The Scrape Run depends only on the `PageFetcher` protocol, so tests pass a fake.
`HttpxPageFetcher` is the real one and owns politeness (ADR 0002): at least
`MIN_DELAY_SECONDS` plus random extra between requests, and a User-Agent that
names the tool only.
"""

import random
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

import httpx

USER_AGENT = "job-scout/0.1"
MIN_DELAY_SECONDS = 5.0
MAX_JITTER_SECONDS = 3.0
TIMEOUT_SECONDS = 30.0


@dataclass(frozen=True)
class Page:
    """The page was fetched; `html` is its body."""

    html: str


@dataclass(frozen=True)
class Blocked:
    """The site refused us (403, 429, captcha). Never retried; the run must stop."""

    reason: str


@dataclass(frozen=True)
class FetchFailed:
    """A transient failure (timeout, 5xx, network error). Worth retrying or skipping."""

    reason: str


type FetchResult = Page | Blocked | FetchFailed


class PageFetcher(Protocol):
    def fetch(self, url: str) -> FetchResult: ...


class HttpxPageFetcher:
    """Fetches pages over HTTP, keeping politeness delays between requests."""

    def __init__(
        self,
        client: httpx.Client | None = None,
        *,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        jitter: Callable[[], float] = lambda: random.uniform(0.0, MAX_JITTER_SECONDS),
    ) -> None:
        self._client = client or httpx.Client(
            headers={"User-Agent": USER_AGENT},
            timeout=TIMEOUT_SECONDS,
            follow_redirects=True,
        )
        self._sleep = sleep
        self._clock = clock
        self._jitter = jitter
        self._last_request_at: float | None = None

    def fetch(self, url: str) -> FetchResult:
        self._wait_politely()
        try:
            response = self._client.get(url, headers={"User-Agent": USER_AGENT})
        except httpx.TimeoutException as error:
            return FetchFailed(f"timeout: {error}")
        except httpx.TransportError as error:
            return FetchFailed(f"network error: {error}")
        finally:
            self._last_request_at = self._clock()
        if response.status_code in (403, 429):
            return Blocked(f"HTTP {response.status_code}")
        if response.status_code >= 500:
            return FetchFailed(f"HTTP {response.status_code}")
        if response.status_code != 200:
            return FetchFailed(f"unexpected HTTP {response.status_code}")
        return Page(html=response.text)

    def close(self) -> None:
        self._client.close()

    def _wait_politely(self) -> None:
        if self._last_request_at is None:
            return
        wanted = MIN_DELAY_SECONDS + self._jitter()
        elapsed = self._clock() - self._last_request_at
        if elapsed < wanted:
            self._sleep(wanted - elapsed)
