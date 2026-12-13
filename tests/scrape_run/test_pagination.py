"""Pagination and the stop rules, driven through the Scrape Run entry point."""

from scrape_run.run import run_scrape
from tests.support.fakes import FakePageFetcher
from tests.support.mock_db import MockDb
from tests.support.onlinejobs_pages import FakeJob, FakeResult, job_page, search_page


def _search_url(offset: int, keyword: str = "developer") -> str:
    site = "https://www.onlinejobs.ph/jobseekers/jobsearch"
    if offset == 0:
        return f"{site}?jobkeyword={keyword}"
    return f"{site}/{offset}?jobkeyword={keyword}"


def _results(first_id: int, count: int) -> list[FakeResult]:
    return [FakeResult(first_id + i, f"Made Up Dev {first_id + i}") for i in range(count)]


def _job_pages(results: list[FakeResult]) -> dict[str, str]:
    return {r.url: job_page(FakeJob(r.onlinejobs_id, r.title)) for r in results}


def _saved_ids(db: MockDb) -> list[int]:
    return sorted(saved.post.onlinejobs_id for saved in db.job_posts)


def test_first_run_walks_search_pages_until_they_run_out() -> None:
    db = MockDb()
    page_one, page_two = _results(1000, 30), _results(2000, 5)
    fetcher = FakePageFetcher(
        {
            _search_url(0): search_page(page_one, total=35),
            _search_url(30): search_page(page_two, total=35),
            _search_url(60): search_page([], total=35),
            **_job_pages(page_one + page_two),
        }
    )

    summary = run_scrape("developer", fetcher, db)

    assert summary.outcome.stop_reason == "caught_up"
    assert summary.outcome.search_pages_fetched == 3
    assert summary.outcome.new_job_posts_saved == 35
    assert _saved_ids(db) == [r.onlinejobs_id for r in page_one + page_two]


def test_second_run_with_nothing_new_fetches_one_search_page() -> None:
    db = MockDb()
    page_one, page_two = _results(1000, 30), _results(2000, 5)
    fetcher = FakePageFetcher(
        {
            _search_url(0): search_page(page_one, total=35),
            _search_url(30): search_page(page_two, total=35),
            _search_url(60): search_page([], total=35),
            **_job_pages(page_one + page_two),
        }
    )
    run_scrape("developer", fetcher, db)
    fetcher.requested.clear()

    summary = run_scrape("developer", fetcher, db)

    assert summary.outcome.stop_reason == "caught_up"
    assert summary.outcome.new_job_posts_saved == 0
    assert summary.outcome.search_pages_fetched == 1
    assert fetcher.requested == [_search_url(0)]


def test_on_a_mixed_page_only_unseen_job_posts_are_fetched() -> None:
    db = MockDb()
    old = _results(1000, 3)
    run_scrape(
        "developer",
        FakePageFetcher(
            {
                _search_url(0): search_page(old),
                _search_url(30): search_page([], total=3),
                **_job_pages(old),
            }
        ),
        db,
    )
    new = _results(5000, 2)
    fetcher = FakePageFetcher(
        {
            _search_url(0): search_page(new + old),
            _search_url(30): search_page([], total=5),
            **_job_pages(new + old),
        }
    )

    summary = run_scrape("developer", fetcher, db)

    assert summary.outcome.stop_reason == "caught_up"
    assert summary.outcome.new_job_posts_saved == 2
    assert summary.outcome.job_posts_fetched == 2
    assert fetcher.requested == [_search_url(0), new[0].url, new[1].url, _search_url(30)]
    assert _saved_ids(db) == [1000, 1001, 1002, 5000, 5001]


def test_run_stops_with_page_cap_after_15_search_pages() -> None:
    db = MockDb()
    pages = {offset: _results(10_000 + offset, 30) for offset in range(0, 30 * 16, 30)}
    fetcher = FakePageFetcher(
        {
            **{_search_url(offset): search_page(results) for offset, results in pages.items()},
            **_job_pages([r for results in pages.values() for r in results]),
        }
    )

    summary = run_scrape("developer", fetcher, db)

    assert summary.outcome.stop_reason == "page_cap"
    assert summary.outcome.search_pages_fetched == 15
    assert summary.outcome.new_job_posts_saved == 15 * 30
    assert _search_url(30 * 15) not in fetcher.requested


def test_second_keyword_does_not_duplicate_a_saved_job_post() -> None:
    db = MockDb()
    shared = _results(1000, 1)
    first = run_scrape(
        "developer",
        FakePageFetcher(
            {
                _search_url(0): search_page(shared),
                _search_url(30): search_page([], total=1),
                **_job_pages(shared),
            }
        ),
        db,
    )
    only_designer = _results(7000, 1)
    fetcher = FakePageFetcher(
        {
            _search_url(0, "designer"): search_page(only_designer + shared),
            _search_url(30, "designer"): search_page([], total=2),
            **_job_pages(only_designer + shared),
        }
    )

    summary = run_scrape("designer", fetcher, db)

    assert summary.outcome.new_job_posts_saved == 1
    assert shared[0].url not in fetcher.requested
    assert _saved_ids(db) == [1000, 7000]
    [first_post] = [saved for saved in db.job_posts if saved.post.onlinejobs_id == 1000]
    assert first_post.first_scrape_run_id == first.scrape_run_id
