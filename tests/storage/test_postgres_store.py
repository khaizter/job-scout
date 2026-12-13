"""The Postgres Store against the migrated test database."""

from datetime import UTC, date, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from storage import PostgresStore, RecordedInDatabase, RunOutcome, ScrapedJobPost, StopReason
from storage.models import JobPost, ScrapeRun

STARTED = datetime(2026, 12, 14, 6, 0, tzinfo=UTC)
FINISHED = datetime(2026, 12, 14, 6, 5, tzinfo=UTC)


def _outcome(stop_reason: StopReason = "caught_up", error_detail: str | None = None) -> RunOutcome:
    return RunOutcome(
        stop_reason=stop_reason,
        search_pages_fetched=2,
        job_posts_fetched=3,
        new_job_posts_saved=1,
        error_detail=error_detail,
        started_at=STARTED,
        finished_at=FINISHED,
    )


def test_finishing_a_run_records_its_outcome_and_database_size(session: Session) -> None:
    store = PostgresStore(session)
    store.start_run("developer", STARTED)

    recorded = store.finish_run(_outcome(stop_reason="blocked", error_detail="https://x: captcha"))

    assert isinstance(recorded, RecordedInDatabase)
    run = session.get_one(ScrapeRun, recorded.scrape_run_id)
    assert (run.keyword, run.started_at, run.finished_at) == ("developer", STARTED, FINISHED)
    assert (run.search_pages_fetched, run.job_posts_fetched, run.new_job_posts_saved) == (2, 3, 1)
    assert (run.stop_reason, run.error_detail) == ("blocked", "https://x: captcha")
    assert run.database_size_bytes is not None and run.database_size_bytes > 0


def _post(onlinejobs_id: int) -> ScrapedJobPost:
    return ScrapedJobPost(
        onlinejobs_id=onlinejobs_id,
        url=f"https://www.onlinejobs.ph/jobseekers/job/{onlinejobs_id}",
        title="Python Developer",
        posted_at=STARTED,
        updated_at=date(2026, 12, 13),
        type_of_work="Full Time",
        wage_text="$1,000/month",
        hours_per_week_text="40",
        description_markdown="Build things.",
        scraped_at=STARTED,
    )


def test_a_saved_job_post_counts_as_already_saved(session: Session) -> None:
    store = PostgresStore(session)
    store.start_run("developer", STARTED)

    store.save(_post(101))

    assert store.already_saved([101, 102]) == {101}
    assert store.already_saved([]) == set()


def test_job_posts_saved_before_a_stop_stay_saved(session: Session) -> None:
    store = PostgresStore(session)
    store.start_run("developer", STARTED)
    store.save(_post(101))

    recorded = store.finish_run(_outcome(stop_reason="error", error_detail="boom"))
    assert isinstance(recorded, RecordedInDatabase)

    later = PostgresStore(session)
    later.start_run("designer", FINISHED)
    assert later.already_saved([101]) == {101}
    post = session.scalars(select(JobPost).where(JobPost.onlinejobs_id == 101)).one()
    assert post.first_scrape_run_id == recorded.scrape_run_id
    assert post.title == "Python Developer"


def test_a_job_post_is_saved_once_by_onlinejobs_id(session: Session) -> None:
    store = PostgresStore(session)
    store.start_run("developer", STARTED)
    store.save(_post(101))

    with pytest.raises(IntegrityError):
        store.save(_post(101))

    recorded = store.finish_run(_outcome(stop_reason="error", error_detail="duplicate"))
    assert isinstance(recorded, RecordedInDatabase)
    assert session.get_one(ScrapeRun, recorded.scrape_run_id).stop_reason == "error"
    assert len(session.scalars(select(JobPost)).all()) == 1
