"""Command line: run one Scrape Run against the database in DATABASE_URL.

Usage: uv run python -m job_scout [--keyword developer]
"""

import argparse
import sys
from contextlib import ExitStack

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from job_scout.database import create_engine_from_env
from job_scout.fetcher import HttpxPageFetcher, PageFetcher
from job_scout.scrape_run import run_scrape


def main(
    argv: list[str] | None = None,
    *,
    fetcher: PageFetcher | None = None,
    engine: Engine | None = None,
) -> int:
    """Run one Scrape Run; return 1 if it stopped `blocked` or `error`, else 0.

    `fetcher` and `engine` default to the real site and DATABASE_URL; tests pass their own.
    """
    parser = argparse.ArgumentParser(prog="job_scout", description=__doc__)
    parser.add_argument("--keyword", default="developer", help="search keyword")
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
    return 1 if summary.stop_reason in ("blocked", "error") else 0


if __name__ == "__main__":
    sys.exit(main())
