"""Storage: SQLAlchemy models and queries for Job Posts and Scrape Runs."""

from collections.abc import Iterable
from datetime import date, datetime
from typing import Literal

from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer, String, Text, select, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

type StopReason = Literal["caught_up", "blocked", "page_cap", "error"]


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


def saved_onlinejobs_ids(session: Session, candidates: Iterable[int]) -> set[int]:
    """Which of the candidate onlinejobs IDs are already saved."""
    ids = list(candidates)
    if not ids:
        return set()
    return set(session.scalars(select(JobPost.onlinejobs_id).where(JobPost.onlinejobs_id.in_(ids))))


def database_size_bytes(session: Session) -> int:
    """Size of the current database, as Postgres reports it."""
    return session.execute(text("SELECT pg_database_size(current_database())")).scalar_one()
