"""Command line: run one Scrape Run against the database in DATABASE_URL, then back it up.

Usage: uv run python -m job_scout [--keyword developer] [--no-backup]
"""

import argparse
import sys
from collections.abc import Callable
from contextlib import ExitStack
from pathlib import Path

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from job_scout.backup import BackupFailed, backup_from_env
from job_scout.database import create_engine_from_env
from job_scout.fetcher import HttpxPageFetcher, PageFetcher
from job_scout.scrape_run import run_scrape


def main(
    argv: list[str] | None = None,
    *,
    fetcher: PageFetcher | None = None,
    engine: Engine | None = None,
    backup: Callable[[], Path] = backup_from_env,
) -> int:
    """Run one Scrape Run, then the backup (ADR 0003), whatever way the run stopped.

    Return 1 if the run stopped `blocked` or `error` or the backup failed, else 0.
    A failed backup never undoes the Job Posts the run saved.
    `fetcher`, `engine` and `backup` default to the real site, DATABASE_URL and a
    pg_dump into BACKUP_DIR; tests pass their own.
    """
    parser = argparse.ArgumentParser(prog="job_scout", description=__doc__)
    parser.add_argument("--keyword", default="developer", help="search keyword")
    parser.add_argument("--no-backup", action="store_true", help="skip the backup after the run")
    args = parser.parse_args(argv)
    keyword: str = args.keyword

    with ExitStack() as cleanup:
        if engine is None:
            engine = create_engine_from_env()
            cleanup.callback(engine.dispose)
        if fetcher is None:
            real_fetcher = HttpxPageFetcher()
            cleanup.callback(real_fetcher.close)
            fetcher = real_fetcher
        with Session(engine) as session:
            summary = run_scrape(keyword, fetcher, session)

    print(
        f"Scrape Run {summary.scrape_run_id} ({summary.keyword!r}): {summary.stop_reason}; "
        f"{summary.search_pages_fetched} search pages, {summary.job_posts_fetched} job pages, "
        f"{summary.new_job_posts_saved} new Job Posts"
    )
    if summary.error_detail:
        print(f"detail: {summary.error_detail}", file=sys.stderr)
    run_failed = summary.stop_reason in ("blocked", "error")

    if args.no_backup:
        return 1 if run_failed else 0
    try:
        dump = backup()
    except BackupFailed as error:
        print(f"Backup FAILED: {error}", file=sys.stderr)
        return 1
    print(f"Backup written: {dump}")
    return 1 if run_failed else 0


if __name__ == "__main__":
    sys.exit(main())
