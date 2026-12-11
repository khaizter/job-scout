"""Alembic environment: the database URL comes from DATABASE_URL, never alembic.ini.

Tests may pass an open connection in `config.attributes["connection"]` instead.
"""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import Connection, MetaData

from job_scout.database import create_engine_from_env, database_url
from job_scout.storage import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Set to the models' MetaData once storage models exist, for autogenerate.
target_metadata: MetaData = Base.metadata


def run_migrations_offline() -> None:
    """Emit SQL to stdout without connecting."""
    context.configure(
        url=database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations on a connection passed in by tests, or on DATABASE_URL."""
    given = config.attributes.get("connection")
    if isinstance(given, Connection):
        _run_on(given)
        return
    engine = create_engine_from_env()
    with engine.connect() as connection:
        _run_on(connection)
    engine.dispose()


def _run_on(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
