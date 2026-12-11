"""Daily backup: a dated `pg_dump` of the database into a cloud-synced folder (ADR 0003).

Usage (backup only, no Scrape Run): uv run python -m job_scout.backup
"""

import os
import subprocess
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import make_url

from job_scout.database import database_url

DUMPS_KEPT = 14
"""How many dumps the backup folder keeps; older ones are deleted."""

_PREFIX = "job-scout-"
_SUFFIX = ".dump"


class BackupFailed(Exception):
    """The dump could not be written. Old dumps are left untouched."""


def backup_database(
    url: str,
    backup_dir: Path,
    *,
    now: datetime | None = None,
    pg_dump: Sequence[str] = ("pg_dump",),
    keep: int = DUMPS_KEPT,
) -> Path:
    """Dump the database at `url` into `backup_dir`, then keep only the `keep` newest dumps.

    `url` is a SQLAlchemy URL (as in DATABASE_URL). The dump is pg_dump's custom format,
    named after the UTC time, e.g. `job-scout-20261212T120000Z.dump`; restore it with
    `pg_restore`. `pg_dump` is the command to run, written to stdout; it must be at
    least the server's major version (pg_dump refuses a newer server).
    Raises BackupFailed if the dump fails; nothing half-written is left behind.
    """
    moment = (now or datetime.now(UTC)).astimezone(UTC)
    if not backup_dir.is_dir():
        raise BackupFailed(f"backup folder {backup_dir} does not exist")
    dump = backup_dir / f"{_PREFIX}{moment:%Y%m%dT%H%M%SZ}{_SUFFIX}"
    partial = dump.with_name(dump.name + ".partial")

    sa_url = make_url(url)
    libpq_url = sa_url.set(drivername="postgresql", password=None).render_as_string(
        hide_password=False
    )
    env = dict(os.environ)
    if sa_url.password is not None:
        env["PGPASSWORD"] = str(sa_url.password)

    command = [*pg_dump, "--format=custom", "--no-owner", "--no-privileges", libpq_url]
    try:
        with partial.open("wb") as out:
            result = subprocess.run(command, stdout=out, stderr=subprocess.PIPE, env=env)
    except OSError as error:
        partial.unlink(missing_ok=True)
        raise BackupFailed(f"could not run pg_dump: {error}") from error
    if result.returncode != 0:
        partial.unlink(missing_ok=True)
        detail = result.stderr.decode(errors="replace").strip()
        raise BackupFailed(f"pg_dump exited {result.returncode}: {detail}")
    partial.replace(dump)

    _delete_old_dumps(backup_dir, keep)
    return dump


def _delete_old_dumps(backup_dir: Path, keep: int) -> None:
    # Names sort by time, so the newest are last.
    dumps = sorted(backup_dir.glob(f"{_PREFIX}*{_SUFFIX}"), key=lambda path: path.name)
    for old in dumps[:-keep]:
        old.unlink()


def backup_from_env() -> Path:
    """Back up DATABASE_URL into BACKUP_DIR (pg_dump from PATH)."""
    folder = os.environ.get("BACKUP_DIR")
    if not folder:
        raise BackupFailed("BACKUP_DIR is not set; see .env.example")
    return backup_database(database_url(), Path(folder))


def main() -> int:
    try:
        dump = backup_from_env()
    except BackupFailed as error:
        print(f"Backup FAILED: {error}", file=sys.stderr)
        return 1
    print(f"Backup written: {dump}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
