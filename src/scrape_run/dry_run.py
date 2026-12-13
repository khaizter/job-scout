"""The dry run: a Store that writes a Scrape Run to a JSON file instead of the database.

It reports nothing as already saved, keeps saved Job Posts in memory, and when the
run finishes writes one JSON file to `dry-runs/` at the repo root (gitignored, ADR 0002).
"""

import itertools
import re
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel

from storage import RunOutcome, RunRecorded, ScrapedJobPost
from storage.models import StopReason

DRY_RUN_DIR = Path(__file__).resolve().parents[2] / "dry-runs"
"""Where dry runs write their JSON files: a gitignored folder in the repo (ADR 0002)."""


class _DryRunRecord(BaseModel):
    """What a dry run would have recorded in `scrape_run` (no id, no database size)."""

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
        self._started_at: datetime | None = None
        self._job_posts: list[ScrapedJobPost] = []

    def start_run(self, keyword: str, started_at: datetime) -> None:
        self._keyword = keyword
        self._started_at = started_at

    def already_saved(self, onlinejobs_ids: Iterable[int]) -> set[int]:
        return set()  # Every Search Result counts as unseen.

    def save(self, post: ScrapedJobPost) -> None:
        self._job_posts.append(post)

    def finish_run(self, outcome: RunOutcome) -> RunRecorded:
        if self._keyword is None or self._started_at is None:
            raise RuntimeError("start_run first")
        record = _DryRunRecord(
            keyword=self._keyword,
            started_at=self._started_at,
            finished_at=outcome.finished_at,
            search_pages_fetched=outcome.search_pages_fetched,
            job_posts_fetched=outcome.job_posts_fetched,
            new_job_posts_saved=outcome.new_job_posts_saved,
            stop_reason=outcome.stop_reason,
            error_detail=outcome.error_detail,
        )
        try:
            path = _write(_DryRunFile(scrape_run=record, job_posts=self._job_posts), self._folder)
        except OSError as error:
            return RunRecorded(failure=f"could not write the dry-run file: {error}")
        return RunRecorded(file=path)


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
