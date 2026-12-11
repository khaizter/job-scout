"""The real page fetcher's politeness, over a mock transport (no network)."""

from itertools import pairwise

import httpx

from job_scout.fetcher import Blocked, FetchFailed, FetchResult, HttpxPageFetcher, Page


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []

    def time(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def test_requests_are_at_least_five_seconds_apart_plus_jitter_with_a_plain_user_agent() -> None:
    seen: list[tuple[float, str]] = []
    clock = FakeClock()

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((clock.now, request.headers["User-Agent"]))
        return httpx.Response(200, text="<html>ok</html>")

    fetcher = HttpxPageFetcher(
        httpx.Client(transport=httpx.MockTransport(handler)),
        sleep=clock.sleep,
        clock=clock.time,
        jitter=lambda: 1.5,
    )

    first = fetcher.fetch("https://www.onlinejobs.ph/a")
    clock.now += 2.0  # time spent parsing between requests counts towards the delay
    fetcher.fetch("https://www.onlinejobs.ph/b")
    fetcher.fetch("https://www.onlinejobs.ph/c")

    assert first == Page(html="<html>ok</html>")
    times = [at for at, _ in seen]
    assert [later - earlier for earlier, later in pairwise(times)] == [
        6.5,
        6.5,
    ]
    assert {agent for _, agent in seen} == {"job-scout/0.1"}


def test_429_is_reported_as_blocked() -> None:
    fetcher = HttpxPageFetcher(
        httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(429))),
        sleep=lambda _: None,
    )

    assert isinstance(fetcher.fetch("https://www.onlinejobs.ph/a"), Blocked)


def _fetch_once(response: httpx.Response) -> FetchResult:
    fetcher = HttpxPageFetcher(
        httpx.Client(transport=httpx.MockTransport(lambda _: response)),
        sleep=lambda _: None,
    )
    return fetcher.fetch("https://www.onlinejobs.ph/a")


def test_403_is_reported_as_blocked() -> None:
    assert isinstance(_fetch_once(httpx.Response(403)), Blocked)


def test_a_cloudflare_challenge_is_blocked_not_a_retryable_server_error() -> None:
    challenge = httpx.Response(503, headers={"cf-mitigated": "challenge"}, text="")

    assert isinstance(_fetch_once(challenge), Blocked)


def test_a_404_is_a_fetch_failure_not_worth_retrying() -> None:
    result = _fetch_once(httpx.Response(404))

    assert isinstance(result, FetchFailed)
    assert not result.retryable


def test_a_plain_503_is_worth_retrying() -> None:
    result = _fetch_once(httpx.Response(503))

    assert isinstance(result, FetchFailed)
    assert result.retryable
