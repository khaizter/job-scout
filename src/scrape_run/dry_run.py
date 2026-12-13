"""The dry run: a Store that writes a Scrape Run to a JSON file instead of the database.

It reports nothing as already saved, keeps saved Job Posts in memory, and when the
run finishes writes one JSON file to `dry-runs/` at the repo root. The folder is
gitignored because it holds scraped content, which is never committed or republished
(ADR 0002 allows personal use only).
"""

import itertools
import re
from collections.abc import Iterable
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel

from storage import (
    NotRecorded,
    RecordedInFile,
    RunOutcome,
    RunRecorded,
    ScrapedJobPost,
    StopReason,
    started,
)

DRY_RUN_DIR = Path(__file__).resolve().parents[2] / "dry-runs"
"""Where dry runs write their JSON files: a gitignored folder in the repo."""


class _DryRunRecord(BaseModel):
    """What a dry run would have recorded in `scrape_run` (no id, no database size).

    Its keyword plus every RunOutcome field, flat, as the dry-run file has always held it.
    """

    keyword: str
    started_at: datetime
    finished_at: datetime
    search_pages_fetched: int
    job_posts_fetched: int
    new_job_posts_saved: int
    stop_reason: StopReason
    error_detail: str | None


class _DryRunFile(BaseModel):
    """The JSON a dry run writes: its record and every Job Post it fetched and parsed."""

    scrape_run: _DryRunRecord
    job_posts: list[ScrapedJobPost]


class DryRunStore:
    """The Store for a dry run: no database; the run is written to a file in `folder`."""

    def __init__(self, folder: Path = DRY_RUN_DIR) -> None:
        self._folder = folder
        self._keyword: str | None = None
        self._job_posts: list[ScrapedJobPost] = []

    def start_run(self, keyword: str, started_at: datetime) -> None:
        self._keyword = keyword  # The start time comes again with the outcome.

    def already_saved(self, onlinejobs_ids: Iterable[int]) -> set[int]:
        return set()  # Every Search Result counts as unseen.

    def save(self, post: ScrapedJobPost) -> None:
        self._job_posts.append(post)

    def finish_run(self, outcome: RunOutcome) -> RunRecorded:
        record = _DryRunRecord(keyword=started(self._keyword), **asdict(outcome))
        try:
            path = _write(_DryRunFile(scrape_run=record, job_posts=self._job_posts), self._folder)
        except OSError as error:
            return NotRecorded(f"could not write the dry-run file: {error}")
        return RecordedInFile(path)


def _write(dry_run: _DryRunFile, folder: Path) -> Path:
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
