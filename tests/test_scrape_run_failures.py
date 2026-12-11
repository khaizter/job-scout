"""How a Scrape Run backs off when the site objects and survives flaky pages."""

from fakes import FakePageFetcher
from onlinejobs_pages import FakeJob, FakeResult, captcha_page, job_page, search_page
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from job_scout.__main__ import main
from job_scout.fetcher import Blocked, FetchFailed
from job_scout.scrape_run import run_scrape
from job_scout.storage import JobPost, ScrapeRun

FIRST_SEARCH_PAGE = "https://www.onlinejobs.ph/jobseekers/jobsearch?jobkeyword=developer"
PAST_THE_END = "https://www.onlinejobs.ph/jobseekers/jobsearch/30?jobkeyword=developer"

FIRST = FakeResult(1111111, "First Developer")
SECOND = FakeResult(2222222, "Second Developer")
THIRD = FakeResult(3333333, "Third Developer")


def _job(result: FakeResult) -> str:
    return job_page(FakeJob(result.onlinejobs_id, result.title))


def _saved_ids(session: Session) -> list[int]:
    return list(session.scalars(select(JobPost.onlinejobs_id).order_by(JobPost.onlinejobs_id)))


def test_a_429_mid_run_stops_as_blocked_keeps_saved_posts_and_exits_non_zero(
    session: Session, migrated_engine: Engine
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
        ["--keyword", "developer", "--no-backup"], fetcher=fetcher, engine=migrated_engine
    )

    assert exit_code != 0
    assert _saved_ids(session) == [FIRST.onlinejobs_id]
    run = session.scalars(select(ScrapeRun)).one()
    assert run.stop_reason == "blocked"
    assert run.error_detail is not None
    assert "429" in run.error_detail
    assert THIRD.url not in fetcher.requested


def test_a_captcha_page_stops_the_run_as_blocked(session: Session) -> None:
    fetcher = FakePageFetcher(
        {
            FIRST_SEARCH_PAGE: search_page([FIRST, SECOND]),
            FIRST.url: captcha_page(),
            SECOND.url: _job(SECOND),
        }
    )

    summary = run_scrape("developer", fetcher, session)

    assert summary.stop_reason == "blocked"
    assert summary.error_detail is not None
    assert "captcha" in summary.error_detail
    assert _saved_ids(session) == []
    assert SECOND.url not in fetcher.requested


def test_a_timeout_then_a_success_on_retry_saves_the_post(session: Session) -> None:
    sleeps: list[float] = []
    fetcher = FakePageFetcher(
        {
            FIRST_SEARCH_PAGE: search_page([FIRST]),
            FIRST.url: [FetchFailed("timeout"), _job(FIRST)],
            PAST_THE_END: search_page([]),
        }
    )

    summary = run_scrape("developer", fetcher, session, sleep=sleeps.append)

    assert summary.stop_reason == "caught_up"
    assert _saved_ids(session) == [FIRST.onlinejobs_id]
    assert fetcher.requested.count(FIRST.url) == 2
    assert len(sleeps) == 1
    assert sleeps[0] > 0


def test_a_page_still_failing_past_the_retry_limit_is_skipped_and_the_run_continues(
    session: Session,
) -> None:
    sleeps: list[float] = []
    fetcher = FakePageFetcher(
        {
            FIRST_SEARCH_PAGE: search_page([FIRST, SECOND]),
            FIRST.url: [FetchFailed("timeout"), FetchFailed("HTTP 503"), FetchFailed("HTTP 502")],
            SECOND.url: _job(SECOND),
            PAST_THE_END: search_page([]),
        }
    )

    summary = run_scrape("developer", fetcher, session, sleep=sleeps.append)

    assert summary.stop_reason == "caught_up"
    assert _saved_ids(session) == [SECOND.onlinejobs_id]
    assert fetcher.requested.count(FIRST.url) == 3  # the first try and two retries
    assert len(sleeps) == 2
    assert sleeps[1] > sleeps[0]


def test_an_unexpected_exception_records_error_with_detail_and_exits_non_zero(
    session: Session, migrated_engine: Engine
) -> None:
    fetcher = FakePageFetcher(
        {
            FIRST_SEARCH_PAGE: search_page([FIRST, SECOND]),
            FIRST.url: _job(FIRST),
            SECOND.url: "<html><body>Not a job page at all</body></html>",
        }
    )

    exit_code = main(
        ["--keyword", "developer", "--no-backup"], fetcher=fetcher, engine=migrated_engine
    )

    assert exit_code != 0
    assert _saved_ids(session) == [FIRST.onlinejobs_id]
    run = session.scalars(select(ScrapeRun)).one()
    assert run.stop_reason == "error"
    assert run.error_detail is not None
    assert "ParseError" in run.error_detail
