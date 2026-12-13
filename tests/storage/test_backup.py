"""Daily backup: a dated pg_dump of the database after each Scrape Run (ADR 0003).

pg_dump runs inside the Compose `db` container (the host has no Postgres tools),
so the database URL here is the one that container sees.
"""

import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from scrape_run.command_line import main
from storage import PostgresStore
from storage.backup import BackupFailed, backup_database
from storage.models import JobPost
from tests.support.fakes import FakePageFetcher
from tests.support.onlinejobs_pages import FakeJob, FakeResult, job_page, search_page

PG_DUMP_IN_DB_CONTAINER = ["docker", "compose", "exec", "-T", "-e", "PGPASSWORD", "db", "pg_dump"]
DATABASE_URL_IN_DB_CONTAINER = "postgresql+psycopg://job_scout:job_scout@localhost:5432/job_scout"

NOON = datetime(2026, 12, 12, 12, 0, 0, tzinfo=UTC)


def test_writes_a_dated_custom_format_dump_into_the_backup_folder(
    migrated_engine: Engine, tmp_path: Path
) -> None:
    dump = backup_database(
        DATABASE_URL_IN_DB_CONTAINER, tmp_path, now=NOON, pg_dump=PG_DUMP_IN_DB_CONTAINER
    )

    assert dump == tmp_path / "job-scout-20261212T120000Z.dump"
    assert dump.read_bytes().startswith(b"PGDMP")  # pg_dump custom format, restorable
    assert [p.name for p in tmp_path.iterdir()] == [dump.name]


def test_keeps_only_the_14_newest_dumps(migrated_engine: Engine, tmp_path: Path) -> None:
    older = [tmp_path / f"job-scout-202611{day:02d}T120000Z.dump" for day in range(1, 16)]
    for path in older:
        path.write_bytes(b"PGDMP old")
    unrelated = tmp_path / "notes.txt"
    unrelated.write_text("not a dump")

    dump = backup_database(
        DATABASE_URL_IN_DB_CONTAINER, tmp_path, now=NOON, pg_dump=PG_DUMP_IN_DB_CONTAINER
    )

    remaining = sorted(p.name for p in tmp_path.glob("*.dump"))
    assert len(remaining) == 14
    assert remaining[-1] == dump.name
    assert remaining[0] == "job-scout-20261103T120000Z.dump"  # the two oldest are gone
    assert unrelated.exists()


def test_a_failed_dump_raises_and_leaves_no_file_behind(
    migrated_engine: Engine, tmp_path: Path
) -> None:
    for day in range(1, 16):
        (tmp_path / f"job-scout-202611{day:02d}T120000Z.dump").write_bytes(b"PGDMP old")

    with pytest.raises(BackupFailed, match="no_such_database"):
        backup_database(
            "postgresql+psycopg://job_scout:job_scout@localhost:5432/no_such_database",
            tmp_path,
            now=NOON,
            pg_dump=PG_DUMP_IN_DB_CONTAINER,
        )

    # Nothing half-written, and no old dump deleted to make room for a dump that failed.
    assert len(list(tmp_path.iterdir())) == 15


def test_the_dump_holds_the_saved_rows(migrated_engine: Engine, tmp_path: Path) -> None:
    with migrated_engine.begin() as connection:
        connection.execute(text("TRUNCATE job_post, scrape_run RESTART IDENTITY CASCADE"))
        connection.execute(
            text(
                "INSERT INTO scrape_run (keyword, started_at, search_pages_fetched,"
                " job_posts_fetched, new_job_posts_saved) VALUES ('backup-marker', now(), 0, 0, 0)"
            )
        )

    dump = backup_database(
        DATABASE_URL_IN_DB_CONTAINER, tmp_path, now=NOON, pg_dump=PG_DUMP_IN_DB_CONTAINER
    )

    restored_sql = subprocess.run(
        ["docker", "compose", "exec", "-T", "db", "pg_restore", "--data-only", "-f", "-"],
        input=dump.read_bytes(),
        capture_output=True,
        check=True,
    ).stdout
    assert b"backup-marker" in restored_sql


FIRST_SEARCH_PAGE = "https://www.onlinejobs.ph/jobseekers/jobsearch?jobkeyword=developer"
PAST_THE_END = "https://www.onlinejobs.ph/jobseekers/jobsearch/30?jobkeyword=developer"
POST = FakeResult(1111111, "First Developer")


def _one_post_site() -> FakePageFetcher:
    return FakePageFetcher(
        {
            FIRST_SEARCH_PAGE: search_page([POST]),
            POST.url: job_page(FakeJob(POST.onlinejobs_id, POST.title)),
            PAST_THE_END: search_page([]),
        }
    )


def test_a_scrape_run_is_followed_by_a_backup(session: Session, tmp_path: Path) -> None:
    def backup() -> Path:
        return backup_database(
            DATABASE_URL_IN_DB_CONTAINER, tmp_path, pg_dump=PG_DUMP_IN_DB_CONTAINER
        )

    exit_code = main(
        ["--keyword", "developer"],
        fetcher=_one_post_site(),
        store=PostgresStore(session),
        backup=backup,
    )

    assert exit_code == 0
    assert len(list(tmp_path.glob("job-scout-*.dump"))) == 1


def test_a_failed_backup_exits_non_zero_and_keeps_the_saved_job_posts(
    session: Session,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def backup() -> Path:
        return backup_database(
            "postgresql+psycopg://job_scout:job_scout@localhost:5432/no_such_database",
            tmp_path,
            pg_dump=PG_DUMP_IN_DB_CONTAINER,
        )

    exit_code = main(
        ["--keyword", "developer"],
        fetcher=_one_post_site(),
        store=PostgresStore(session),
        backup=backup,
    )

    assert exit_code != 0
    assert "Backup FAILED" in capsys.readouterr().err
    saved = list(session.scalars(select(JobPost.onlinejobs_id)))
    assert saved == [POST.onlinejobs_id]
    assert list(tmp_path.iterdir()) == []
