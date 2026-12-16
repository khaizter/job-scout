"""Storage: SQLAlchemy models and queries for Job Posts, Scrape Runs and Labels."""

from collections.abc import Iterable
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    FetchedValue,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    func,
    select,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

type StopReason = Literal["caught_up", "blocked", "page_cap", "error"]

# The allowed values of each Label enum field; the `label` CHECK constraints match them.
type EmploymentType = Literal["full_time", "part_time", "gig"]
type RoleCategory = Literal[
    "software_dev",
    "design",
    "video",
    "writing",
    "marketing",
    "virtual_assistant",
    "customer_support",
    "sales",
    "bookkeeping",
    "data_entry",
    "project_management",
    "other",
]
type Seniority = Literal["junior", "mid", "senior", "lead"]
type SalaryPeriod = Literal["hour", "day", "week", "month", "project"]
type Shift = Literal["day", "night", "flexible"]


def is_failure(stop_reason: StopReason) -> bool:
    """A run that stopped `blocked` or `error` failed; `caught_up` and `page_cap` did not."""
    return stop_reason in ("blocked", "error")


class Base(DeclarativeBase):
    pass


class ScrapeRun(Base):
    """One pass over the search pages for a keyword, and why it stopped."""

    __tablename__ = "scrape_run"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    keyword: Mapped[str] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    search_pages_fetched: Mapped[int] = mapped_column(Integer, default=0)
    job_posts_fetched: Mapped[int] = mapped_column(Integer, default=0)
    new_job_posts_saved: Mapped[int] = mapped_column(Integer, default=0)
    stop_reason: Mapped[StopReason | None] = mapped_column(String(16))
    error_detail: Mapped[str | None] = mapped_column(Text)
    database_size_bytes: Mapped[int | None] = mapped_column(BigInteger)


class JobPost(Base):
    """One job ad, stored once whichever keyword finds it. No HTML is stored."""

    __tablename__ = "job_post"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    onlinejobs_id: Mapped[int] = mapped_column(BigInteger, unique=True)
    url: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[date | None]
    type_of_work: Mapped[str | None] = mapped_column(Text)
    wage_text: Mapped[str | None] = mapped_column(Text)
    hours_per_week_text: Mapped[str | None] = mapped_column(Text)
    description_markdown: Mapped[str] = mapped_column(Text)
    scraped_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    first_scrape_run_id: Mapped[int] = mapped_column(ForeignKey("scrape_run.id"))


def _text_array() -> Mapped[list[str]]:
    return mapped_column(ARRAY(Text), server_default=text("'{}'"))


class Label(Base):
    """The user's own hand-written answer for one Job Post, typed into the table editor.

    NULL means the Job Post doesn't say; an empty array means it lists none.
    """

    __tablename__ = "label"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_post_id: Mapped[int] = mapped_column(ForeignKey("job_post.id"), unique=True)
    employment_type: Mapped[EmploymentType | None] = mapped_column(Text)
    role_category: Mapped[RoleCategory | None] = mapped_column(Text)
    seniority: Mapped[Seniority | None] = mapped_column(Text)
    years_experience_min: Mapped[int | None] = mapped_column(Integer)
    salary_min: Mapped[Decimal | None] = mapped_column(Numeric)
    salary_max: Mapped[Decimal | None] = mapped_column(Numeric)
    salary_currency: Mapped[str | None] = mapped_column(Text)
    salary_period: Mapped[SalaryPeriod | None] = mapped_column(Text)
    hours_per_week_min: Mapped[int | None] = mapped_column(Integer)
    hours_per_week_max: Mapped[int | None] = mapped_column(Integer)
    shift: Mapped[Shift | None] = mapped_column(Text)
    client_timezone: Mapped[str | None] = mapped_column(Text)
    company_name: Mapped[str | None] = mapped_column(Text)
    tools_required: Mapped[list[str]] = _text_array()
    tools_nice_to_have: Mapped[list[str]] = _text_array()
    application_steps: Mapped[list[str]] = _text_array()
    would_apply: Mapped[bool | None] = mapped_column(Boolean)
    apply_reason: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    labeled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # A database trigger sets updated_at on every update, the ORM's included.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), server_onupdate=FetchedValue()
    )


def saved_onlinejobs_ids(session: Session, candidates: Iterable[int]) -> set[int]:
    """Which of the candidate onlinejobs IDs are already saved."""
    ids = list(candidates)
    if not ids:
        return set()
    return set(session.scalars(select(JobPost.onlinejobs_id).where(JobPost.onlinejobs_id.in_(ids))))


def database_size_bytes(session: Session) -> int:
    """Size of the current database, as Postgres reports it."""
    return session.execute(text("SELECT pg_database_size(current_database())")).scalar_one()
