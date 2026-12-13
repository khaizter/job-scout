"""Live structure check report, driven through its entry point with a fake page fetcher."""

from scraping.fetcher import Blocked, FetchResult
from scraping.structure_check import check_live_structure
from tests.support.fakes import FakePageFetcher
from tests.support.onlinejobs_pages import FakeJob, FakeResult, job_page, search_page

FIRST_SEARCH_PAGE = "https://www.onlinejobs.ph/jobseekers/jobsearch?jobkeyword=developer"
WIDGET = FakeResult(1234567, "Widget Backend Developer")


def test_every_field_found_on_both_pages_passes_with_two_requests() -> None:
    fetcher = FakePageFetcher(
        {
            FIRST_SEARCH_PAGE: search_page([WIDGET, FakeResult(7654321, "Gadget Dev")]),
            WIDGET.url: job_page(FakeJob(1234567, "Widget Backend Developer")),
        }
    )

    report = check_live_structure(fetcher, keyword="developer")

    assert report.ok
    assert fetcher.requested == [FIRST_SEARCH_PAGE, WIDGET.url]
    assert {(check.page, check.field) for check in report.checks} >= {
        ("search", "onlinejobs ID"),
        ("search", "title"),
        ("search", "posted at"),
        ("job", "job section"),
        ("job", "type of work"),
        ("job", "wage"),
        ("job", "hours per week"),
        ("job", "date updated"),
    }
    assert all(check.found for check in report.checks)


def test_a_field_missing_from_the_job_page_fails_and_names_that_field() -> None:
    fetcher = FakePageFetcher(
        {
            FIRST_SEARCH_PAGE: search_page([WIDGET]),
            WIDGET.url: job_page(FakeJob(1234567, "Widget Backend Developer", date_updated=None)),
        }
    )

    report = check_live_structure(fetcher, keyword="developer")

    assert not report.ok
    assert [(c.page, c.field) for c in report.checks if not c.found] == [("job", "date updated")]


def test_a_wage_shown_as_not_given_still_counts_as_found() -> None:
    fetcher = FakePageFetcher(
        {
            FIRST_SEARCH_PAGE: search_page([WIDGET]),
            WIDGET.url: job_page(FakeJob(1234567, "Widget Backend Developer", wage="N/A")),
        }
    )

    report = check_live_structure(fetcher, keyword="developer")

    assert report.ok


class BlockingFetcher:
    def __init__(self) -> None:
        self.requested: list[str] = []

    def fetch(self, url: str) -> FetchResult:
        self.requested.append(url)
        return Blocked("HTTP 403")


def test_a_blocked_search_page_fails_without_requesting_a_job_page() -> None:
    fetcher = BlockingFetcher()

    report = check_live_structure(fetcher, keyword="developer")

    assert not report.ok
    assert fetcher.requested == [FIRST_SEARCH_PAGE]
    assert [(c.page, c.field, c.detail) for c in report.checks] == [
        ("search", "page", "Blocked: HTTP 403")
    ]


def test_a_search_page_without_results_block_or_search_results_fails() -> None:
    no_block = FakePageFetcher({FIRST_SEARCH_PAGE: "<html><body>changed</body></html>"})
    no_results = FakePageFetcher({FIRST_SEARCH_PAGE: search_page([])})

    assert not check_live_structure(no_block, keyword="developer").ok
    assert not check_live_structure(no_results, keyword="developer").ok
    assert no_block.requested == no_results.requested == [FIRST_SEARCH_PAGE]


def test_a_job_page_without_job_section_fails() -> None:
    fetcher = FakePageFetcher(
        {FIRST_SEARCH_PAGE: search_page([WIDGET]), WIDGET.url: "<html><body>x</body></html>"}
    )

    report = check_live_structure(fetcher, keyword="developer")

    assert not report.ok
    assert ("job", "job section", False) in [(c.page, c.field, c.found) for c in report.checks]


def test_a_field_whose_value_no_longer_parses_fails() -> None:
    fetcher = FakePageFetcher(
        {
            FIRST_SEARCH_PAGE: search_page([WIDGET]),
            WIDGET.url: job_page(
                FakeJob(1234567, "Widget Backend Developer", date_updated="2026-01-02")
            ),
        }
    )

    report = check_live_structure(fetcher, keyword="developer")

    assert [(c.field, c.detail) for c in report.checks if not c.found] == [
        ("date updated", "could not parse '2026-01-02'")
    ]
