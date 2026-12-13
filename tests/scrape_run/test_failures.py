"""How a Scrape Run backs off when the site objects and survives flaky pages."""

from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from scrape_run.command_line import main
from scrape_run.run import run_scrape
from scraping.fetcher import Blocked, FetchFailed
from storage import PostgresStore
from storage.models import JobPost, ScrapeRun
from tests.support.fakes import FakePageFetcher
from tests.support.mock_db import MockDb
from tests.support.onlinejobs_pages import FakeJob, FakeResult, captcha_page, job_page, search_page

FIRST_SEARCH_PAGE = "https://www.onlinejobs.ph/jobseekers/jobsearch?jobkeyword=developer"
PAST_THE_END = "https://www.onlinejobs.ph/jobseekers/jobsearch/30?jobkeyword=developer"

FIRST = FakeResult(1111111, "First Developer")
SECOND = FakeResult(2222222, "Second Developer")
THIRD = FakeResult(3333333, "Third Developer")


def _job(result: FakeResult) -> str:
    return job_page(FakeJob(result.onlinejobs_id, result.title))


def _no_backup() -> Path:
    return Path("backup-not-taken.dump")


def _saved_ids(session: Session) -> list[int]:
    return list(session.scalars(select(JobPost.onlinejobs_id).order_by(JobPost.onlinejobs_id)))


def _mock_saved_ids(db: MockDb) -> list[int]:
    return sorted(saved.post.onlinejobs_id for saved in db.job_posts)


def test_a_429_mid_run_stops_as_blocked_keeps_saved_posts_and_exits_non_zero(
    session: Session,
) -> None:
    fetcher = FakePageFetcher(
        {
            FIRST_SEARCH_PAGE: search_page([FIRST, SECOND, THIRD]),
            FIRST.url: _job(FIRST),
            SECOND.url: Blocked("HTTP 429"),
            THIRD.url: _job(THIRD),
        }
    )

    exit_code = main(
        ["--keyword", "developer"], fetcher=fetcher, store=PostgresStore(session), backup=_no_backup
    )

    assert exit_code != 0
    assert _saved_ids(session) == [FIRST.onlinejobs_id]
    run = session.scalars(select(ScrapeRun)).one()
    assert run.stop_reason == "blocked"
    assert run.error_detail is not None
    assert "429" in run.error_detail
    assert THIRD.url not in fetcher.requested


def test_a_captcha_page_stops_the_run_as_blocked() -> None:
    db = MockDb()
    fetcher = FakePageFetcher(
        {
            FIRST_SEARCH_PAGE: search_page([FIRST, SECOND]),
            FIRST.url: captcha_page(),
            SECOND.url: _job(SECOND),
        }
    )

    summary = run_scrape("developer", fetcher, db)

    assert summary.outcome.stop_reason == "blocked"
    assert summary.error_detail is not None
    assert "captcha" in summary.error_detail
    assert _mock_saved_ids(db) == []
    assert SECOND.url not in fetcher.requested


def test_a_blocked_search_page_stops_the_run_as_blocked_before_any_job_page() -> None:
    db = MockDb()
    fetcher = FakePageFetcher({FIRST_SEARCH_PAGE: Blocked("HTTP 403")})

    summary = run_scrape("developer", fetcher, db)

    assert summary.outcome.stop_reason == "blocked"
    assert summary.error_detail == f"{FIRST_SEARCH_PAGE}: HTTP 403"
    assert summary.outcome.search_pages_fetched == 0
    assert fetcher.requested == [FIRST_SEARCH_PAGE]
    [run] = db.scrape_runs
    assert run.outcome is not None
    assert run.outcome.stop_reason == "blocked"


def test_a_timeout_then_a_success_on_retry_saves_the_post() -> None:
    db = MockDb()
    sleeps: list[float] = []
    fetcher = FakePageFetcher(
        {
            FIRST_SEARCH_PAGE: search_page([FIRST]),
            FIRST.url: [FetchFailed("timeout"), _job(FIRST)],
            PAST_THE_END: search_page([]),
        }
    )

    summary = run_scrape("developer", fetcher, db, sleep=sleeps.append)

    assert summary.outcome.stop_reason == "caught_up"
    assert _mock_saved_ids(db) == [FIRST.onlinejobs_id]
    assert fetcher.requested.count(FIRST.url) == 2
    assert len(sleeps) == 1
    assert sleeps[0] > 0


def test_a_page_still_failing_past_the_retry_limit_is_skipped_and_the_run_continues() -> None:
    db = MockDb()
    sleeps: list[float] = []
    fetcher = FakePageFetcher(
        {
            FIRST_SEARCH_PAGE: search_page([FIRST, SECOND]),
            FIRST.url: [FetchFailed("timeout"), FetchFailed("HTTP 503"), FetchFailed("HTTP 502")],
            SECOND.url: _job(SECOND),
            PAST_THE_END: search_page([]),
        }
    )

    summary = run_scrape("developer", fetcher, db, sleep=sleeps.append)

    assert summary.outcome.stop_reason == "caught_up"
    assert _mock_saved_ids(db) == [SECOND.onlinejobs_id]
    assert fetcher.requested.count(FIRST.url) == 3  # the first try and two retries
    assert len(sleeps) == 2
    assert sleeps[1] > sleeps[0]


def test_a_job_page_that_does_not_parse_is_skipped_and_the_run_goes_on() -> None:
    db = MockDb()
    fetcher = FakePageFetcher(
        {
            FIRST_SEARCH_PAGE: search_page([FIRST, SECOND, THIRD]),
            FIRST.url: _job(FIRST),
            SECOND.url: "<html><body>Not a job page at all</body></html>",
            THIRD.url: _job(THIRD),
            PAST_THE_END: search_page([]),
        }
    )

    summary = run_scrape("developer", fetcher, db)

    assert summary.outcome.stop_reason == "caught_up"
    assert _mock_saved_ids(db) == [FIRST.onlinejobs_id, THIRD.onlinejobs_id]
    assert summary.outcome.job_posts_fetched == 3
    assert summary.outcome.new_job_posts_saved == 2
    assert summary.error_detail is not None
    assert SECOND.url in summary.error_detail
    assert "ParseError" in summary.error_detail


def test_an_unexpected_exception_records_error_with_detail_and_exits_non_zero() -> None:
    db = MockDb()
    fetcher = FakePageFetcher(
        {
            FIRST_SEARCH_PAGE: search_page([FIRST]),
            FIRST.url: _job(FIRST),
            PAST_THE_END: "<html><body>Not a search page at all</body></html>",
        }
    )

    exit_code = main(["--keyword", "developer"], fetcher=fetcher, store=db, backup=_no_backup)

    assert exit_code != 0
    assert _mock_saved_ids(db) == [FIRST.onlinejobs_id]
    [scrape_run] = db.scrape_runs
    run = scrape_run.outcome
    assert run is not None
    assert run.stop_reason == "error"
    assert run.job_posts_fetched == 1
    assert run.error_detail is not None
    assert "ParseError" in run.error_detail


SECOND_SEARCH_PAGE = PAST_THE_END
THIRD_SEARCH_PAGE = "https://www.onlinejobs.ph/jobseekers/jobsearch/60?jobkeyword=developer"
FOURTH_SEARCH_PAGE = "https://www.onlinejobs.ph/jobseekers/jobsearch/90?jobkeyword=developer"


def test_a_search_page_still_failing_past_the_retry_limit_is_skipped_and_the_walk_goes_on() -> None:
    db = MockDb()
    fetcher = FakePageFetcher(
        {
            FIRST_SEARCH_PAGE: search_page([FIRST]),
            FIRST.url: _job(FIRST),
            SECOND_SEARCH_PAGE: FetchFailed("HTTP 503"),
            THIRD_SEARCH_PAGE: search_page([SECOND]),
            SECOND.url: _job(SECOND),
            FOURTH_SEARCH_PAGE: search_page([]),
        }
    )

    summary = run_scrape("developer", fetcher, db, sleep=lambda _: None)

    assert summary.outcome.stop_reason == "caught_up"
    assert _mock_saved_ids(db) == [FIRST.onlinejobs_id, SECOND.onlinejobs_id]
    assert fetcher.requested.count(SECOND_SEARCH_PAGE) == 3  # the first try and two retries
    assert summary.outcome.search_pages_fetched == 3
    assert summary.error_detail is not None
    assert SECOND_SEARCH_PAGE in summary.error_detail
    assert "503" in summary.error_detail


def test_a_job_page_that_is_gone_is_skipped_without_retrying() -> None:
    db = MockDb()
    sleeps: list[float] = []
    fetcher = FakePageFetcher(
        {
            FIRST_SEARCH_PAGE: search_page([FIRST, SECOND]),
            FIRST.url: FetchFailed("HTTP 404", retryable=False),
            SECOND.url: _job(SECOND),
            PAST_THE_END: search_page([]),
        }
    )

    summary = run_scrape("developer", fetcher, db, sleep=sleeps.append)

    assert summary.outcome.stop_reason == "caught_up"
    assert _mock_saved_ids(db) == [SECOND.onlinejobs_id]
    assert fetcher.requested.count(FIRST.url) == 1
    assert sleeps == []
