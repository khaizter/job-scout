"""What every Store does, checked on the Postgres Store and the mock db alike."""

from collections.abc import Callable
from datetime import UTC, date, datetime

import pytest
from sqlalchemy.orm import Session

from storage import PostgresStore, RecordedInDatabase, RunOutcome, ScrapedJobPost, Store
from tests.support.mock_db import MockDb

STARTED = datetime(2026, 12, 14, 6, 0, tzinfo=UTC)
FINISHED = datetime(2026, 12, 14, 6, 5, tzinfo=UTC)

type MakeStore = Callable[[], Store]


# The Postgres variant asks for `session` at run time, which collection can't see,
# so this one fixture param carries the `db` marker the conftest adds elsewhere.
@pytest.fixture(params=[pytest.param("postgres", marks=pytest.mark.db), "mock_db"])
def make_store(request: pytest.FixtureRequest) -> MakeStore:
    """Makes Stores that share one database: a Postgres one, or one mock db."""
    if request.param == "postgres":
        session: Session = request.getfixturevalue("session")
        return lambda: PostgresStore(session)
    db = MockDb()
    return lambda: db


def _post(onlinejobs_id: int) -> ScrapedJobPost:
    return ScrapedJobPost(
        onlinejobs_id=onlinejobs_id,
        url=f"https://www.onlinejobs.ph/jobseekers/job/{onlinejobs_id}",
        title="Python Developer",
        posted_at=STARTED,
        updated_at=date(2026, 12, 13),
        type_of_work="Full Time",
        wage_text=None,
        hours_per_week_text=None,
        description_markdown="Build things.",
        scraped_at=STARTED,
    )


def _outcome() -> RunOutcome:
    return RunOutcome(
        stop_reason="caught_up",
        search_pages_fetched=1,
        job_posts_fetched=1,
        new_job_posts_saved=1,
        error_detail=None,
        started_at=STARTED,
        finished_at=FINISHED,
    )


def test_nothing_is_saved_in_an_empty_store(make_store: MakeStore) -> None:
    store = make_store()
    store.start_run("developer", STARTED)

    assert store.already_saved([101, 102]) == set()


def test_job_posts_saved_in_one_run_are_already_saved_in_the_next(make_store: MakeStore) -> None:
    first = make_store()
    first.start_run("developer", STARTED)
    first.save(_post(101))
    assert first.already_saved([101, 102]) == {101}
    first_recorded = first.finish_run(_outcome())

    second = make_store()
    second.start_run("designer", FINISHED)
    assert second.already_saved([101, 102]) == {101}
    second_recorded = second.finish_run(_outcome())

    assert isinstance(first_recorded, RecordedInDatabase)
    assert isinstance(second_recorded, RecordedInDatabase)
    assert first_recorded.scrape_run_id != second_recorded.scrape_run_id
