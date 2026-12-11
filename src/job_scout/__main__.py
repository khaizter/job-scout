"""Command line: run one Scrape Run against the database in DATABASE_URL.

Usage: uv run python -m job_scout [--keyword developer]
"""

import argparse
import sys

from sqlalchemy.orm import Session

from job_scout.database import create_engine_from_env
from job_scout.fetcher import HttpxPageFetcher
from job_scout.scrape_run import run_scrape


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="job_scout", description=__doc__)
    parser.add_argument("--keyword", default="developer", help="search keyword")
    args = parser.parse_args(argv)
    keyword: str = args.keyword

    engine = create_engine_from_env()
    fetcher = HttpxPageFetcher()
    try:
        with Session(engine) as session:
            summary = run_scrape(keyword, fetcher, session)
    finally:
        fetcher.close()
        engine.dispose()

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
