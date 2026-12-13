"""Command line: run one Scrape Run against the database in DATABASE_URL, then back it up.

Usage: uv run job-scout [--keyword developer] [--pages N] [--dry-run]

To try a run by hand without touching real data, `--dry-run --pages N` uses no
database and no backup, and writes what it fetched to a JSON file in dry-runs/.
"""

import argparse
import sys
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path

from scrape_run.dry_run import DRY_RUN_DIR, DryRunStore
from scrape_run.run import SEARCH_PAGE_CAP, run_scrape
from scraping.fetcher import HttpxPageFetcher, PageFetcher
from storage import Store, open_postgres_store
from storage.backup import BackupFailed, backup_from_env


def main(
    argv: list[str] | None = None,
    *,
    fetcher: PageFetcher | None = None,
    store: Store | None = None,
    backup: Callable[[], Path] = backup_from_env,
    dry_run_dir: Path = DRY_RUN_DIR,
) -> int:
    """Run one Scrape Run, then the backup (ADR 0003), whatever way the run stopped.

    Return 1 if the run stopped `blocked` or `error` or the backup failed, else 0.
    A failed backup never undoes the Job Posts the run saved.
    With `--dry-run` there is no database and no backup; the run writes a JSON file
    into `dry_run_dir`, and failing to write it also returns 1.
    A real run records into `store`, by default the Postgres Store on DATABASE_URL;
    a dry run records into the dry-run Store instead.
    `fetcher`, `store`, `backup` and `dry_run_dir` default to the real site, DATABASE_URL,
    a pg_dump into BACKUP_DIR and dry-runs/ in the repo; tests pass their own.
    """
    parser = argparse.ArgumentParser(prog="job-scout", description=__doc__)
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
    dry_run: bool = args.dry_run

    with (
        _page_fetcher(fetcher) as live_fetcher,
        _store(store, dry_run=dry_run, dry_run_dir=dry_run_dir) as run_store,
    ):
        summary = run_scrape(
            args.keyword,
            live_fetcher,
            run_store,
            page_limit=SEARCH_PAGE_CAP if args.pages is None else args.pages,
        )

    outcome = summary.outcome
    name = "Dry run" if dry_run else f"Scrape Run {summary.scrape_run_id}"
    print(
        f"{name} ({summary.keyword!r}): {outcome.stop_reason}; "
        f"{outcome.search_pages_fetched} search pages, {outcome.job_posts_fetched} job pages, "
        f"{outcome.new_job_posts_saved} new Job Posts"
    )
    if summary.error_detail:
        print(f"detail: {summary.error_detail}", file=sys.stderr)
    if summary.dry_run_file is not None:
        print(f"Dry run written: {summary.dry_run_file}")
    backed_up = dry_run or _back_up(backup)
    return 1 if summary.failed or not backed_up else 0


def _back_up(backup: Callable[[], Path]) -> bool:
    """Run the backup and report it; False if it failed."""
    try:
        dump = backup()
    except BackupFailed as error:
        print(f"Backup FAILED: {error}", file=sys.stderr)
        return False
    print(f"Backup written: {dump}")
    return True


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


@contextmanager
def _store(store: Store | None, *, dry_run: bool, dry_run_dir: Path) -> Generator[Store]:
    """The dry-run Store (no database connection), the given Store, or Postgres's."""
    if dry_run:
        yield DryRunStore(dry_run_dir)
        return
    if store is not None:
        yield store
        return
    with open_postgres_store() as postgres:
        yield postgres
