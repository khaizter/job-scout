"""Scrape Run behavior, driven through its entry point with a fake page fetcher."""

from datetime import UTC, date, datetime

from fakes import FakePageFetcher
from onlinejobs_pages import FakeJob, FakeResult, job_page, search_page
from sqlalchemy import select
from sqlalchemy.orm import Session

from job_scout.scrape_run import run_scrape
from job_scout.storage import JobPost, ScrapeRun

FIRST_SEARCH_PAGE = "https://www.onlinejobs.ph/jobseekers/jobsearch?jobkeyword=developer"
PAST_THE_END = "https://www.onlinejobs.ph/jobseekers/jobsearch/30?jobkeyword=developer"


def test_first_run_saves_every_job_post_on_the_first_search_page(session: Session) -> None:
    widget = FakeResult(
        1234567,
        "Widget Backend Developer",
        posted_manila="2026-01-02 09:15:00",
        posted_utc="2026-01-02 01:15:00",
    )
    gadget = FakeResult(7654321, "Gadget Dev", with_logo=True)
    fetcher = FakePageFetcher(
        {
            FIRST_SEARCH_PAGE: search_page([widget, gadget]),
            PAST_THE_END: search_page([], total=2),
            widget.url: job_page(
                FakeJob(
                    1234567,
                    "Widget Backend Developer",
                    type_of_work="Full Time",
                    wage="$5 - $15 per hour",
                    hours_per_week="48",
                    date_updated="Jan 03, 2026",
                    description_html="We build made-up widgets. <br />\n<br />\nApply now.",
                )
            ),
            gadget.url: job_page(FakeJob(7654321, "Gadget Dev")),
        }
    )

    run_scrape("developer", fetcher, session)

    posts = session.scalars(select(JobPost).order_by(JobPost.onlinejobs_id)).all()
    assert [post.onlinejobs_id for post in posts] == [1234567, 7654321]
    widget_post = posts[0]
    assert (
        widget_post.url
        == "https://www.onlinejobs.ph/jobseekers/job/widget-backend-developer-1234567"
    )
    assert widget_post.title == "Widget Backend Developer"
    assert widget_post.posted_at == datetime(2026, 1, 2, 1, 15, tzinfo=UTC)
    assert widget_post.updated_at == date(2026, 1, 3)
    assert widget_post.type_of_work == "Full Time"
    assert widget_post.wage_text == "$5 - $15 per hour"
    assert widget_post.hours_per_week_text == "48"
    assert "We build made-up widgets." in widget_post.description_markdown
    assert "Apply now." in widget_post.description_markdown
    assert "<" not in widget_post.description_markdown

    run = session.scalars(select(ScrapeRun)).one()
    assert all(post.first_scrape_run_id == run.id for post in posts)
    assert all(post.scraped_at >= run.started_at for post in posts)
    assert run.keyword == "developer"
    assert run.finished_at is not None
    assert run.finished_at >= run.started_at
    assert run.search_pages_fetched == 2
    assert run.job_posts_fetched == 2
    assert run.new_job_posts_saved == 2
    assert run.stop_reason == "caught_up"
    assert run.database_size_bytes is not None
    assert run.database_size_bytes > 0
    assert fetcher.requested == [FIRST_SEARCH_PAGE, widget.url, gadget.url, PAST_THE_END]


def _scrape_one(session: Session, job: FakeJob, result: FakeResult | None = None) -> JobPost:
    """Run a Scrape Run whose only Search Result is `job`, and return the saved Job Post."""
    result = result or FakeResult(job.onlinejobs_id, job.title)
    fetcher = FakePageFetcher(
        {
            FIRST_SEARCH_PAGE: search_page([result]),
            PAST_THE_END: search_page([], total=1),
            result.url: job_page(job),
        }
    )
    run_scrape("developer", fetcher, session)
    return session.scalars(select(JobPost)).one()


def test_negotiable_wage_and_missing_fields_are_saved_as_null(session: Session) -> None:
    job = FakeJob(
        2222222,
        "Vague Developer",
        wage="Negotiable",
        type_of_work=None,
        hours_per_week="N/A",
        date_updated=None,
    )
    result = FakeResult(2222222, "Vague Developer", posted_manila="", posted_utc="")

    post = _scrape_one(session, job, result)

    assert post.wage_text is None
    assert post.type_of_work is None
    assert post.hours_per_week_text is None
    assert post.updated_at is None
    assert post.posted_at is None


def test_markdown_keeps_bullet_lists_and_link_urls(session: Session) -> None:
    job = FakeJob(
        3333333,
        "Listy Developer",
        description_html=(
            "What you will do:<br />\n"
            "<ul><li>Write the made-up API</li><li>Review code daily</li></ul>\n"
            'Test task: <a href="https://example.com/test-task">see the brief</a><br />\n'
            "Line two."
        ),
    )

    post = _scrape_one(session, job)

    markdown = post.description_markdown
    assert "- Write the made-up API\n- Review code daily" in markdown
    assert "[see the brief](https://example.com/test-task)" in markdown
    assert "What you will do:\n" in markdown
    assert "<" not in markdown
