"""Page fetcher: given a URL, return its HTML or a typed failure.

The Scrape Run depends only on the `PageFetcher` protocol, so tests pass a fake.
`HttpxPageFetcher` is the real one and owns politeness (ADR 0002): at least
`MIN_DELAY_SECONDS` plus random extra between requests, and a User-Agent that
names the tool only.
"""

import random
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

import httpx

USER_AGENT = "job-scout/0.1"
MIN_DELAY_SECONDS = 5.0
MAX_JITTER_SECONDS = 3.0
TIMEOUT_SECONDS = 30.0
RETRY_BACKOFF_SECONDS = (15.0, 45.0)
"""Wait before each retry of a transient failure; its length is the retry limit."""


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
    """The page could not be fetched; the Scrape Run skips it.

    A timeout, 5xx or network error is `retryable` (worth retrying with backoff);
    any other unexpected status (e.g. 404) is not.
    """

    reason: str
    retryable: bool = True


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
        if "cf-mitigated" in response.headers:
            return Blocked(f"HTTP {response.status_code}: Cloudflare challenge")
        if response.status_code in (403, 429):
            return Blocked(f"HTTP {response.status_code}")
        if response.status_code >= 500:
            return FetchFailed(f"HTTP {response.status_code}")
        if response.status_code != 200:
            return FetchFailed(f"unexpected HTTP {response.status_code}", retryable=False)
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


# Markers of a Cloudflare challenge or block page. Every normal onlinejobs.ph page loads
# Cloudflare's passive `/cdn-cgi/challenge-platform/` script, so that path is NOT a marker.
_CAPTCHA_TITLE = re.compile(r"<title>\s*(Just a moment\.\.\.|Attention Required!)", re.IGNORECASE)
_CAPTCHA_SCRIPT_MARKERS = ("window._cf_chl_opt", "challenges.cloudflare.com/turnstile")


def looks_like_captcha(html: str) -> bool:
    """True if `html` is a Cloudflare challenge or block page rather than real content."""
    return bool(_CAPTCHA_TITLE.search(html)) or any(m in html for m in _CAPTCHA_SCRIPT_MARKERS)


class CarefulPageFetcher:
    """Wraps any `PageFetcher` so the Scrape Run backs off when the site objects
    and survives flaky pages.

    A captcha page served as a normal page becomes `Blocked`. `Blocked` is never
    retried. A `retryable` `FetchFailed` is retried after each wait in
    `RETRY_BACKOFF_SECONDS`; if every retry fails, the last `FetchFailed` is returned.
    """

    def __init__(
        self,
        inner: PageFetcher,
        *,
        sleep: Callable[[float], None] = time.sleep,
        backoff_seconds: tuple[float, ...] = RETRY_BACKOFF_SECONDS,
    ) -> None:
        self._inner = inner
        self._sleep = sleep
        self._backoff_seconds = backoff_seconds

    def fetch(self, url: str) -> FetchResult:
        result = self._fetch_once(url)
        for wait in self._backoff_seconds:
            if not (isinstance(result, FetchFailed) and result.retryable):
                break
            self._sleep(wait)
            result = self._fetch_once(url)
        return result

    def _fetch_once(self, url: str) -> FetchResult:
        result = self._inner.fetch(url)
        if isinstance(result, Page) and looks_like_captcha(result.html):
            return Blocked("captcha page")
        return result
