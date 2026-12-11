"""Live structure check: fetch one real search page and one real job page, run the
parsers and print whether every expected field was found.

Makes at most two requests, 5+ seconds apart, logged out, with the scraper's own
politeness. Writes nothing to the database and saves no page content to disk.
Exits 1 when any expected field is missing.

Usage: uv run scripts/check_live_structure.py [--keyword developer]
"""

import argparse
import sys

from job_scout.fetcher import HttpxPageFetcher
from job_scout.structure_check import check_live_structure


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keyword", default="developer", help="search keyword")
    args = parser.parse_args(argv)
    keyword: str = args.keyword

    fetcher = HttpxPageFetcher()
    try:
        report = check_live_structure(fetcher, keyword=keyword)
    finally:
        fetcher.close()

    for line in report.lines():
        print(line)
    if report.ok:
        print("Every expected field was found.")
        return 0
    print("Some expected fields are MISSING: the site may have changed.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
