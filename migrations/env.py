"""Alembic environment: the database URL comes from DATABASE_URL, never alembic.ini."""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import MetaData

from job_scout.database import create_engine_from_env, database_url

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Set to the models' MetaData once storage models exist, for autogenerate.
target_metadata: MetaData | None = None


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
    """Run migrations against the database named by DATABASE_URL."""
    engine = create_engine_from_env()
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
