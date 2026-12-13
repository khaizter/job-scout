"""The Scraper, driven directly with the fake page fetcher."""

import pytest
from fakes import FakePageFetcher
from onlinejobs_pages import FakeJob, FakeResult, captcha_page, job_page, search_page

from scraping.fetcher import Blocked, FetchFailed
from scraping.onlinejobs import JobPage, ParseError
from scraping.scraper import Scraper, SiteBlocked


def _search_url(offset: int, keyword: str = "developer") -> str:
    site = "https://www.onlinejobs.ph/jobseekers/jobsearch"
    if offset == 0:
        return f"{site}?jobkeyword={keyword}"
    return f"{site}/{offset}?jobkeyword={keyword}"


def _results(first_id: int, count: int) -> list[FakeResult]:
    return [FakeResult(first_id + i, f"Made Up Dev {first_id + i}") for i in range(count)]


def _no_sleep(_: float) -> None:
    pass


def test_search_pages_yields_each_pages_results_up_to_the_page_limit() -> None:
    pages = [_results(1000 * (n + 1), 30) for n in range(3)]
    fetcher = FakePageFetcher(
        {_search_url(30 * n): search_page(page, total=90) for n, page in enumerate(pages)}
    )
    scraper = Scraper(fetcher, sleep=_no_sleep)

    yielded = list(scraper.search_pages("developer", page_limit=2))

    assert [[r.onlinejobs_id for r in page] for page in yielded] == [
        [r.onlinejobs_id for r in pages[0]],
        [r.onlinejobs_id for r in pages[1]],
    ]
    assert fetcher.requested == [_search_url(0), _search_url(30)]
    assert scraper.search_pages_fetched == 2


def test_a_search_page_that_fails_to_fetch_uses_up_a_page_and_is_noted() -> None:
    page_two = _results(2000, 30)
    fetcher = FakePageFetcher(
        {
            _search_url(0): FetchFailed("unexpected HTTP 404", retryable=False),
            _search_url(30): search_page(page_two, total=60),
        }
    )
    scraper = Scraper(fetcher, sleep=_no_sleep)

    yielded = list(scraper.search_pages("developer", page_limit=2))

    assert [[r.onlinejobs_id for r in page] for page in yielded] == [
        [r.onlinejobs_id for r in page_two]
    ]
    assert scraper.search_pages_fetched == 1
    assert scraper.skip_notes == [f"skipped {_search_url(0)}: unexpected HTTP 404"]


def test_the_caller_ends_pagination_by_no_longer_asking_for_pages() -> None:
    fetcher = FakePageFetcher({_search_url(0): search_page([], total=0)})
    scraper = Scraper(fetcher, sleep=_no_sleep)

    for page in scraper.search_pages("developer", page_limit=15):
        assert page == []
        break

    assert fetcher.requested == [_search_url(0)]


@pytest.mark.parametrize(
    ("response", "reason"),
    [(Blocked("HTTP 429"), "HTTP 429"), (captcha_page(), "captcha page")],
)
def test_a_block_raises_site_blocked(response: str | Blocked, reason: str) -> None:
    fetcher = FakePageFetcher({_search_url(0): response})
    scraper = Scraper(fetcher, sleep=_no_sleep)

    with pytest.raises(SiteBlocked) as raised:
        next(scraper.search_pages("developer", page_limit=15))

    assert str(raised.value) == f"{_search_url(0)}: {reason}"
    assert scraper.search_pages_fetched == 0


def test_a_search_page_that_does_not_parse_raises_parse_error() -> None:
    fetcher = FakePageFetcher({_search_url(0): "<html><body>new layout</body></html>"})
    scraper = Scraper(fetcher, sleep=_no_sleep)

    with pytest.raises(ParseError):
        next(scraper.search_pages("developer", page_limit=15))

    assert scraper.search_pages_fetched == 1


def test_job_page_fetches_and_parses_a_search_results_job_page() -> None:
    result = FakeResult(1234, "Made Up Dev")
    fetcher = FakePageFetcher(
        {
            _search_url(0): search_page([result], total=1),
            result.url: job_page(FakeJob(1234, "Made Up Dev", wage="$5/hr")),
        }
    )
    scraper = Scraper(fetcher, sleep=_no_sleep)
    [search_result] = next(scraper.search_pages("developer", page_limit=1))

    page = scraper.job_page(search_result)

    assert isinstance(page, JobPage)
    assert page.wage_text == "$5/hr"
    assert scraper.job_pages_fetched == 1
    assert scraper.skip_notes == []


@pytest.mark.parametrize(
    ("response", "reason"),
    [
        (FetchFailed("unexpected HTTP 404", retryable=False), "unexpected HTTP 404"),
        ("<html><body>no job here</body></html>", "ParseError: job page has no #job-description"),
    ],
)
def test_job_page_that_fails_to_fetch_or_parse_is_skipped_and_noted(
    response: str | FetchFailed, reason: str
) -> None:
    result = FakeResult(1234, "Made Up Dev")
    fetcher = FakePageFetcher(
        {_search_url(0): search_page([result], total=1), result.url: response}
    )
    scraper = Scraper(fetcher, sleep=_no_sleep)
    [search_result] = next(scraper.search_pages("developer", page_limit=1))

    assert scraper.job_page(search_result) == "skipped"
    assert scraper.skip_notes == [f"skipped {result.url}: {reason}"]


def test_a_job_page_that_does_not_parse_still_counts_as_fetched() -> None:
    result = FakeResult(1234, "Made Up Dev")
    fetcher = FakePageFetcher(
        {_search_url(0): search_page([result], total=1), result.url: "<html></html>"}
    )
    scraper = Scraper(fetcher, sleep=_no_sleep)
    [search_result] = next(scraper.search_pages("developer", page_limit=1))

    scraper.job_page(search_result)

    assert scraper.job_pages_fetched == 1


def test_a_blocked_job_page_raises_site_blocked() -> None:
    result = FakeResult(1234, "Made Up Dev")
    fetcher = FakePageFetcher(
        {_search_url(0): search_page([result], total=1), result.url: Blocked("HTTP 403")}
    )
    scraper = Scraper(fetcher, sleep=_no_sleep)
    [search_result] = next(scraper.search_pages("developer", page_limit=1))

    with pytest.raises(SiteBlocked):
        scraper.job_page(search_result)


def test_a_flaky_search_page_is_retried_after_backing_off() -> None:
    results = _results(1000, 3)
    fetcher = FakePageFetcher(
        {_search_url(0): [FetchFailed("timeout"), search_page(results, total=3)]}
    )
    waits: list[float] = []
    scraper = Scraper(fetcher, sleep=waits.append)

    page = next(scraper.search_pages("developer", page_limit=1))

    assert [r.onlinejobs_id for r in page] == [r.onlinejobs_id for r in results]
    assert waits == [15.0]
    assert scraper.skip_notes == []
