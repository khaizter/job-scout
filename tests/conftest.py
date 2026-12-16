import os
from collections.abc import Iterator

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session

from tests.support import REPO_ROOT

_DEFAULT_TEST_DATABASE_URL = "postgresql+psycopg://job_scout:job_scout@localhost:{port}/job_scout"

os.environ.setdefault(
    "TEST_DATABASE_URL",
    _DEFAULT_TEST_DATABASE_URL.format(port=os.environ.get("DB_PORT", "5432")),
)

# Fixtures that need the local Postgres; a test using any of them is marked `db`.
# A fixture that asks for one at run time (`request.getfixturevalue`) is invisible
# to collection, so it names that fixture as its param value instead.
_DATABASE_FIXTURES = {"migrated_engine", "session"}


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Mark `db` every test that uses a database fixture, directly, via another
    fixture, or via a fixture param naming one."""
    for item in items:
        used = set(getattr(item, "fixturenames", ()))
        callspec = getattr(item, "callspec", None)
        if callspec is not None:
            used |= {value for value in callspec.params.values() if isinstance(value, str)}
        if _DATABASE_FIXTURES & used:
            item.add_marker(pytest.mark.db)


@pytest.fixture(scope="session")
def migrated_engine() -> Iterator[Engine]:
    """The local test database, upgraded to the newest migration."""
    engine = create_engine(os.environ["TEST_DATABASE_URL"])
    config = Config(str(REPO_ROOT / "alembic.ini"))
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
    yield engine
    engine.dispose()


@pytest.fixture
def session(migrated_engine: Engine) -> Iterator[Session]:
    """A session on an empty, migrated test database."""
    with migrated_engine.begin() as connection:
        connection.execute(text("TRUNCATE label, job_post, scrape_run RESTART IDENTITY CASCADE"))
    with Session(migrated_engine) as session:
        yield session
