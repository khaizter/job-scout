"""Command line: run one Scrape Run against the database in DATABASE_URL, then back it up.

Usage: uv run python -m job_scout [--keyword developer] [--pages N] [--dry-run]

To try a run by hand without touching real data, `--dry-run --pages N` uses no
database and no backup, and writes what it fetched to a JSON file in dry-runs/.
"""

import argparse
import itertools
import re
import sys
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from job_scout.backup import BackupFailed, backup_from_env
from job_scout.database import create_engine_from_env
from job_scout.fetcher import HttpxPageFetcher, PageFetcher
from job_scout.scrape_run import SEARCH_PAGE_CAP, DryRun, dry_run_scrape, run_scrape
from job_scout.storage import StopReason, is_failure

DRY_RUN_DIR = Path(__file__).resolve().parents[2] / "dry-runs"
"""Where dry runs write their JSON files: a gitignored folder in the repo (ADR 0002)."""


def main(
    argv: list[str] | None = None,
    *,
    fetcher: PageFetcher | None = None,
    engine: Engine | None = None,
    backup: Callable[[], Path] = backup_from_env,
    dry_run_dir: Path = DRY_RUN_DIR,
) -> int:
    """Run one Scrape Run, then the backup (ADR 0003), whatever way the run stopped.

    Return 1 if the run stopped `blocked` or `error` or the backup failed, else 0.
    A failed backup never undoes the Job Posts the run saved.
    With `--dry-run` there is no database and no backup; the run is written to a JSON
    file in `dry_run_dir`, and failing to write it also returns 1.
    `fetcher`, `engine`, `backup` and `dry_run_dir` default to the real site,
    DATABASE_URL, a pg_dump into BACKUP_DIR and dry-runs/ in the repo; tests pass their own.
    """
    parser = argparse.ArgumentParser(prog="job_scout", description=__doc__)
    parser.add_argument("--keyword", default="developer", help="search keyword")
    parser.add_argument(
        "--pages",
        type=_positive_int,
        metavar="N",
        help=f"walk at most the newest N search pages (never more than {SEARCH_PAGE_CAP})",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help=(
            "no database and no backup: fetch every Job Post on the walked pages and write "
            "them to a JSON file in dry-runs/ (needs --pages)"
        ),
    )
    args = parser.parse_args(argv)
    if args.dry_run and args.pages is None:
        parser.error("--dry-run needs --pages N, so a forgotten limit can't walk every page")
    keyword: str = args.keyword
    page_limit: int = SEARCH_PAGE_CAP if args.pages is None else args.pages

    if args.dry_run:
        with _page_fetcher(fetcher) as live_fetcher:
            dry_run = dry_run_scrape(keyword, live_fetcher, page_limit=page_limit)
        return _report_dry_run(dry_run, dry_run_dir)

    owned_engine = engine is None
    engine = create_engine_from_env() if engine is None else engine
    try:
        with _page_fetcher(fetcher) as live_fetcher, Session(engine) as session:
            summary = run_scrape(keyword, live_fetcher, session, page_limit=page_limit)
    finally:
        if owned_engine:
            engine.dispose()

    _print_run(
        f"Scrape Run {summary.scrape_run_id} ({summary.keyword!r})",
        summary.stop_reason,
        summary.search_pages_fetched,
        summary.job_posts_fetched,
        f"{summary.new_job_posts_saved} new Job Posts",
        summary.error_detail,
    )
    run_failed = is_failure(summary.stop_reason)

    try:
        dump = backup()
    except BackupFailed as error:
        print(f"Backup FAILED: {error}", file=sys.stderr)
        return 1
    print(f"Backup written: {dump}")
    return 1 if run_failed else 0


def _positive_int(text: str) -> int:
    problem = f"must be a whole number of pages, 1 or more: {text!r}"
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(problem) from None
    if value < 1:
        raise argparse.ArgumentTypeError(problem)
    return value


@contextmanager
def _page_fetcher(fetcher: PageFetcher | None) -> Generator[PageFetcher]:
    """The given fetcher, or the real site's, closed afterwards."""
    if fetcher is not None:
        yield fetcher
        return
    real_fetcher = HttpxPageFetcher()
    try:
        yield real_fetcher
    finally:
        real_fetcher.close()


def _print_run(
    name: str,
    stop_reason: StopReason,
    search_pages: int,
    job_pages: int,
    job_posts_kept: str,
    error_detail: str | None,
) -> None:
    print(
        f"{name}: {stop_reason}; {search_pages} search pages, {job_pages} job pages, "
        f"{job_posts_kept}"
    )
    if error_detail:
        print(f"detail: {error_detail}", file=sys.stderr)


def _report_dry_run(dry_run: DryRun, folder: Path) -> int:
    run = dry_run.scrape_run
    _print_run(
        f"Dry run ({run.keyword!r})",
        run.stop_reason,
        run.search_pages_fetched,
        run.job_posts_fetched,
        f"{len(dry_run.job_posts)} Job Posts",
        run.error_detail,
    )
    try:
        written = _write_dry_run(dry_run, folder)
    except OSError as error:
        print(f"Dry run file FAILED: {error}", file=sys.stderr)
        return 1
    print(f"Dry run written: {written}")
    return 1 if is_failure(run.stop_reason) else 0


def _write_dry_run(dry_run: DryRun, folder: Path) -> Path:
    """Write the dry run as `dry-run-<UTC start>-<keyword>.json` in `folder`.

    Never overwrites: a second run in the same second gets a `-2` (and so on) suffix.
    """
    run = dry_run.scrape_run
    keyword = re.sub(r"[^A-Za-z0-9_-]+", "-", run.keyword).strip("-") or "keyword"
    stem = f"dry-run-{run.started_at:%Y%m%dT%H%M%SZ}-{keyword}"
    folder.mkdir(parents=True, exist_ok=True)
    content = dry_run.model_dump_json(indent=2) + "\n"
    for attempt in itertools.count(1):
        path = folder / (f"{stem}.json" if attempt == 1 else f"{stem}-{attempt}.json")
        try:
            with path.open("x", encoding="utf-8") as out:
                out.write(content)
        except FileExistsError:
            continue
        return path
    raise AssertionError("unreachable")


if __name__ == "__main__":
    sys.exit(main())
