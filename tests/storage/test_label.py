"""The `label` table against the migrated test database, used as the table editor would."""

from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from storage.models import JobPost, Label, ScrapeRun
from tests.support import REPO_ROOT

STARTED = datetime(2026, 12, 14, 6, 0, tzinfo=UTC)


def _saved_job_post(session: Session) -> int:
    run = ScrapeRun(keyword="developer", started_at=STARTED)
    session.add(run)
    session.flush()
    post = JobPost(
        onlinejobs_id=101,
        url="https://www.onlinejobs.ph/jobseekers/job/101",
        title="Senior React Developer",
        description_markdown="Build things.",
        scraped_at=STARTED,
        first_scrape_run_id=run.id,
    )
    session.add(post)
    session.commit()
    return post.id


def test_a_full_label_round_trips_with_every_field_intact(session: Session) -> None:
    job_post_id = _saved_job_post(session)
    session.add(
        Label(
            job_post_id=job_post_id,
            employment_type="full_time",
            role_category="software_dev",
            seniority="senior",
            years_experience_min=3,
            salary_min=Decimal("30000"),
            salary_max=Decimal("45000.50"),
            salary_currency="PHP",
            salary_period="month",
            hours_per_week_min=20,
            hours_per_week_max=30,
            shift="night",
            client_timezone="America/New_York",
            company_name="Acme",
            tools_required=["react", "typescript"],
            tools_nice_to_have=["figma"],
            application_steps=["send a Loom video", "subject line: Dev"],
            would_apply=True,
            apply_reason="Good fit.",
            notes="Also hiring a designer.",
        )
    )
    session.commit()
    session.expunge_all()

    label = session.scalars(select(Label)).one()
    assert label.job_post_id == job_post_id
    assert (label.employment_type, label.role_category, label.seniority) == (
        "full_time",
        "software_dev",
        "senior",
    )
    assert label.years_experience_min == 3
    assert (label.salary_min, label.salary_max) == (Decimal("30000"), Decimal("45000.50"))
    assert (label.salary_currency, label.salary_period) == ("PHP", "month")
    assert (label.hours_per_week_min, label.hours_per_week_max) == (20, 30)
    assert (label.shift, label.client_timezone, label.company_name) == (
        "night",
        "America/New_York",
        "Acme",
    )
    assert label.tools_required == ["react", "typescript"]
    assert label.tools_nice_to_have == ["figma"]
    assert label.application_steps == ["send a Loom video", "subject line: Dev"]
    assert (label.would_apply, label.apply_reason, label.notes) == (
        True,
        "Good fit.",
        "Also hiring a designer.",
    )


def test_a_label_with_only_its_job_post_leaves_scalars_null_and_arrays_empty(
    session: Session,
) -> None:
    job_post_id = _saved_job_post(session)
    session.add(Label(job_post_id=job_post_id))
    session.commit()
    session.expunge_all()

    label = session.scalars(select(Label)).one()
    assert [
        label.employment_type,
        label.role_category,
        label.seniority,
        label.years_experience_min,
        label.salary_min,
        label.salary_max,
        label.salary_currency,
        label.salary_period,
        label.hours_per_week_min,
        label.hours_per_week_max,
        label.shift,
        label.client_timezone,
        label.company_name,
        label.would_apply,
        label.apply_reason,
        label.notes,
    ] == [None] * 16
    assert (label.tools_required, label.tools_nice_to_have, label.application_steps) == ([], [], [])
    assert label.labeled_at is not None
    assert label.updated_at is not None


def _insert_label(session: Session, **columns: object) -> None:
    """Insert one Label with raw SQL, as the Supabase table editor does."""
    names = ", ".join(columns)
    values = ", ".join(f":{name}" for name in columns)
    session.execute(text(f"INSERT INTO label ({names}) VALUES ({values})"), columns)
    session.commit()


def test_a_second_label_for_the_same_job_post_is_refused(session: Session) -> None:
    job_post_id = _saved_job_post(session)
    _insert_label(session, job_post_id=job_post_id)

    with pytest.raises(IntegrityError, match="label_job_post_id_key"):
        _insert_label(session, job_post_id=job_post_id)


def test_a_label_for_a_missing_job_post_is_refused(session: Session) -> None:
    with pytest.raises(IntegrityError, match="label_job_post_id_fkey"):
        _insert_label(session, job_post_id=999)


@pytest.mark.parametrize(
    "column",
    ["employment_type", "role_category", "seniority", "salary_period", "shift"],
)
def test_an_enum_column_refuses_a_value_outside_its_list(session: Session, column: str) -> None:
    job_post_id = _saved_job_post(session)

    with pytest.raises(IntegrityError, match=f"label_{column}_check"):
        _insert_label(session, job_post_id=job_post_id, **{column: "Full Time"})


@pytest.mark.parametrize(
    ("low", "high", "constraint"),
    [
        ("salary_min", "salary_max", "label_salary_range_check"),
        ("hours_per_week_min", "hours_per_week_max", "label_hours_per_week_range_check"),
    ],
)
def test_a_minimum_above_its_maximum_is_refused(
    session: Session, low: str, high: str, constraint: str
) -> None:
    job_post_id = _saved_job_post(session)

    with pytest.raises(IntegrityError, match=constraint):
        _insert_label(session, job_post_id=job_post_id, **{low: 31, high: 30})


@pytest.mark.parametrize(
    ("low", "high"),
    [("salary_min", "salary_max"), ("hours_per_week_min", "hours_per_week_max")],
)
def test_a_minimum_equal_to_its_maximum_is_accepted(session: Session, low: str, high: str) -> None:
    job_post_id = _saved_job_post(session)

    _insert_label(session, job_post_id=job_post_id, **{low: 30, high: 30})

    assert session.scalars(select(Label)).one().job_post_id == job_post_id


@pytest.mark.parametrize(
    "column",
    [
        "years_experience_min",
        "salary_min",
        "salary_max",
        "hours_per_week_min",
        "hours_per_week_max",
    ],
)
def test_a_negative_number_is_refused(session: Session, column: str) -> None:
    job_post_id = _saved_job_post(session)

    with pytest.raises(IntegrityError, match=f"label_{column}_check"):
        _insert_label(session, job_post_id=job_post_id, **{column: -1})


@pytest.mark.parametrize("currency", ["php", "PH", "PESO"])
def test_a_currency_that_is_not_three_upper_case_letters_is_refused(
    session: Session, currency: str
) -> None:
    job_post_id = _saved_job_post(session)

    with pytest.raises(IntegrityError, match="label_salary_currency_check"):
        _insert_label(session, job_post_id=job_post_id, salary_currency=currency)


def test_a_raw_sql_update_moves_updated_at_and_leaves_labeled_at(session: Session) -> None:
    job_post_id = _saved_job_post(session)
    _insert_label(session, job_post_id=job_post_id)
    before = session.execute(text("SELECT labeled_at, updated_at FROM label")).one()

    session.execute(text("UPDATE label SET notes = 'revised'"))
    session.commit()

    after = session.execute(text("SELECT labeled_at, updated_at FROM label")).one()
    assert after.labeled_at == before.labeled_at
    assert after.updated_at > before.updated_at


def test_an_orm_update_refreshes_updated_at_on_the_loaded_label(session: Session) -> None:
    job_post_id = _saved_job_post(session)
    _insert_label(session, job_post_id=job_post_id)
    label = session.scalars(select(Label)).one()
    before = label.updated_at

    label.notes = "revised"
    session.flush()

    assert label.updated_at > before


def test_the_migration_downgrades_and_upgrades_cleanly(migrated_engine: Engine) -> None:
    config = Config(str(REPO_ROOT / "alembic.ini"))

    def migrate(direction: Callable[[Config, str], None], revision: str) -> None:
        with migrated_engine.begin() as connection:
            config.attributes["connection"] = connection
            direction(config, revision)

    def label_exists() -> bool:
        with migrated_engine.connect() as connection:
            return connection.execute(text("SELECT to_regclass('label')")).scalar() is not None

    migrate(command.downgrade, "0001")
    try:
        assert not label_exists()
    finally:
        migrate(command.upgrade, "head")
    assert label_exists()
