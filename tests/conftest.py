import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from job_scout.database import create_engine_from_env

_DEFAULT_TEST_DATABASE_URL = "postgresql+psycopg://job_scout:job_scout@localhost:{port}/job_scout"

os.environ.setdefault(
    "TEST_DATABASE_URL",
    _DEFAULT_TEST_DATABASE_URL.format(port=os.environ.get("DB_PORT", "5432")),
)

_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session")
def migrated_engine() -> Iterator[Engine]:
    """The local test database, upgraded to the newest migration."""
    engine = create_engine_from_env("TEST_DATABASE_URL")
    config = Config(str(_ROOT / "alembic.ini"))
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
    yield engine
    engine.dispose()


@pytest.fixture
def session(migrated_engine: Engine) -> Iterator[Session]:
    """A session on an empty, migrated test database."""
    with migrated_engine.begin() as connection:
        connection.execute(text("TRUNCATE job_post, scrape_run RESTART IDENTITY CASCADE"))
    with Session(migrated_engine) as session:
        yield session
