"""Trying a Scrape Run by hand: `--pages N` and `--dry-run`, through the command line."""

import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from scrape_run.command_line import main
from scrape_run.dry_run import DRY_RUN_DIR
from scraping.fetcher import Blocked
from storage import RunOutcome
from storage.models import JobPost, ScrapeRun
from tests.support.fakes import FakePageFetcher
from tests.support.mock_db import MockDb
from tests.support.onlinejobs_pages import FakeJob, FakeResult, job_page, search_page


def _search_url(offset: int) -> str:
    site = "https://www.onlinejobs.ph/jobseekers/jobsearch"
    if offset == 0:
        return f"{site}?jobkeyword=developer"
    return f"{site}/{offset}?jobkeyword=developer"


def _results(first_id: int, count: int) -> list[FakeResult]:
    return [FakeResult(first_id + i, f"Made Up Dev {first_id + i}") for i in range(count)]


def _site_with_full_pages(page_count: int) -> FakePageFetcher:
    """A site whose first `page_count` search pages each hold 30 unseen Job Posts."""
    pages = {offset: _results(10_000 + offset, 30) for offset in range(0, 30 * page_count, 30)}
    return FakePageFetcher(
        {
            **{_search_url(offset): search_page(results) for offset, results in pages.items()},
            **{
                r.url: job_page(FakeJob(r.onlinejobs_id, r.title))
                for results in pages.values()
                for r in results
            },
        }
    )


def _no_backup() -> Path:
    return Path("backup-not-taken.dump")


def _only_outcome(db: MockDb) -> RunOutcome:
    """How the mock db's only Scrape Run ended."""
    [run] = db.scrape_runs
    assert run.outcome is not None
    return run.outcome


def test_pages_stops_with_page_cap_after_n_search_pages() -> None:
    fetcher = _site_with_full_pages(5)
    db = MockDb()

    exit_code = main(["--pages", "2"], fetcher=fetcher, store=db, backup=_no_backup)

    assert exit_code == 0
    run = _only_outcome(db)
    assert run.stop_reason == "page_cap"
    assert run.search_pages_fetched == 2
    assert run.new_job_posts_saved == 60
    assert _search_url(60) not in fetcher.requested


def test_pages_still_stops_caught_up_when_a_page_holds_nothing_unseen() -> None:
    results = _results(1000, 3)
    fetcher = FakePageFetcher(
        {
            _search_url(0): search_page(results),
            _search_url(30): search_page([], total=3),
            **{r.url: job_page(FakeJob(r.onlinejobs_id, r.title)) for r in results},
        }
    )
    db = MockDb()

    exit_code = main(["--pages", "5"], fetcher=fetcher, store=db, backup=_no_backup)

    assert exit_code == 0
    run = _only_outcome(db)
    assert run.stop_reason == "caught_up"
    assert run.search_pages_fetched == 2


def test_pages_above_15_still_stops_at_15() -> None:
    fetcher = _site_with_full_pages(16)
    db = MockDb()

    exit_code = main(["--pages", "20"], fetcher=fetcher, store=db, backup=_no_backup)

    assert exit_code == 0
    run = _only_outcome(db)
    assert run.stop_reason == "page_cap"
    assert run.search_pages_fetched == 15
    assert _search_url(30 * 15) not in fetcher.requested


def _backup_must_not_run() -> Path:
    raise AssertionError("a dry run must not back up")


def test_dry_run_without_pages_is_refused_before_any_request(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fetcher = FakePageFetcher({})

    with pytest.raises(SystemExit) as refused:
        main(["--dry-run"], fetcher=fetcher, backup=_backup_must_not_run, dry_run_dir=tmp_path)

    assert refused.value.code != 0
    assert "--dry-run needs --pages" in capsys.readouterr().err
    assert fetcher.requested == []
    assert list(tmp_path.iterdir()) == []


WIDGET = FakeResult(
    1234567,
    "Widget Backend Developer",
    posted_manila="2026-01-02 09:15:00",
    posted_utc="2026-01-02 01:15:00",
)
GADGET = FakeResult(7654321, "Gadget Dev")


def _read_only_dry_run_file(folder: Path) -> dict[str, Any]:
    files = list(folder.iterdir())
    assert len(files) == 1, files
    assert files[0].suffix == ".json"
    return json.loads(files[0].read_text(encoding="utf-8"))


def test_dry_run_writes_the_run_and_every_job_post_to_one_json_file_without_a_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, session: Session
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    fetcher = FakePageFetcher(
        {
            _search_url(0): search_page([WIDGET, GADGET]),
            _search_url(30): search_page([GADGET]),
            WIDGET.url: job_page(
                FakeJob(
                    WIDGET.onlinejobs_id,
                    WIDGET.title,
                    type_of_work="Full Time",
                    wage="$5 - $15 per hour",
                    hours_per_week="48",
                    date_updated="Jan 03, 2026",
                    description_html="We build made-up widgets.",
                )
            ),
            GADGET.url: job_page(FakeJob(GADGET.onlinejobs_id, GADGET.title)),
        }
    )

    exit_code = main(
        ["--dry-run", "--pages", "2"],
        fetcher=fetcher,
        backup=_backup_must_not_run,
        dry_run_dir=tmp_path,
    )

    assert exit_code == 0
    assert fetcher.requested == [_search_url(0), WIDGET.url, GADGET.url, _search_url(30)]
    written = _read_only_dry_run_file(tmp_path)
    run = written["scrape_run"]
    assert run["keyword"] == "developer"
    assert run["stop_reason"] == "page_cap"
    assert run["search_pages_fetched"] == 2
    assert run["job_posts_fetched"] == 2
    assert run["new_job_posts_saved"] == 2
    assert run["error_detail"] is None
    assert datetime.fromisoformat(run["finished_at"]) >= datetime.fromisoformat(run["started_at"])
    assert "database_size_bytes" not in run
    widget, gadget = written["job_posts"]
    assert widget["onlinejobs_id"] == 1234567
    assert widget["url"] == WIDGET.url
    assert widget["title"] == "Widget Backend Developer"
    assert datetime.fromisoformat(widget["posted_at"]) == datetime(2026, 1, 2, 1, 15, tzinfo=UTC)
    assert widget["updated_at"] == "2026-01-03"
    assert widget["type_of_work"] == "Full Time"
    assert widget["wage_text"] == "$5 - $15 per hour"
    assert widget["hours_per_week_text"] == "48"
    assert widget["description_markdown"] == "We build made-up widgets."
    assert datetime.fromisoformat(widget["scraped_at"]) >= datetime.fromisoformat(run["started_at"])
    assert gadget["onlinejobs_id"] == 7654321
    assert session.scalars(select(ScrapeRun)).all() == []
    assert session.scalars(select(JobPost)).all() == []


def test_a_blocked_dry_run_writes_what_it_fetched_so_far_and_exits_non_zero(
    tmp_path: Path,
) -> None:
    third = FakeResult(3333333, "Third Developer")
    fetcher = FakePageFetcher(
        {
            _search_url(0): search_page([WIDGET, GADGET, third]),
            WIDGET.url: job_page(FakeJob(WIDGET.onlinejobs_id, WIDGET.title)),
            GADGET.url: Blocked("HTTP 429"),
            third.url: job_page(FakeJob(third.onlinejobs_id, third.title)),
        }
    )

    exit_code = main(
        ["--dry-run", "--pages", "3"],
        fetcher=fetcher,
        backup=_backup_must_not_run,
        dry_run_dir=tmp_path,
    )

    assert exit_code != 0
    assert third.url not in fetcher.requested
    written = _read_only_dry_run_file(tmp_path)
    assert written["scrape_run"]["stop_reason"] == "blocked"
    assert "429" in written["scrape_run"]["error_detail"]
    assert [post["onlinejobs_id"] for post in written["job_posts"]] == [WIDGET.onlinejobs_id]


def test_a_dry_run_that_cannot_write_its_file_exits_non_zero(tmp_path: Path) -> None:
    not_a_folder = tmp_path / "taken"
    not_a_folder.write_text("a file where the folder should be")
    fetcher = FakePageFetcher({_search_url(0): search_page([])})

    exit_code = main(
        ["--dry-run", "--pages", "1"],
        fetcher=fetcher,
        backup=_backup_must_not_run,
        dry_run_dir=not_a_folder,
    )

    assert exit_code != 0


def test_the_dry_run_folder_is_inside_the_repo_and_gitignored() -> None:
    repo = Path(__file__).resolve().parents[2]
    a_dry_run_file = DRY_RUN_DIR / "dry-run-20261214T090000Z-developer.json"

    assert DRY_RUN_DIR.parent == repo
    ignored = subprocess.run(
        ["git", "check-ignore", "--quiet", "--no-index", str(a_dry_run_file)], cwd=repo
    )
    assert ignored.returncode == 0, "dry-runs/ must be gitignored (scraped content)"


def test_two_dry_runs_in_the_same_second_keep_both_files(tmp_path: Path) -> None:
    def an_empty_site() -> FakePageFetcher:
        return FakePageFetcher({_search_url(0): search_page([])})

    for _ in range(2):
        main(
            ["--dry-run", "--pages", "1"],
            fetcher=an_empty_site(),
            backup=_backup_must_not_run,
            dry_run_dir=tmp_path,
        )

    assert len(list(tmp_path.glob("*.json"))) == 2
