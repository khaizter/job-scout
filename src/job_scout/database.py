"""Database connection settings, read from the environment."""

import os

from sqlalchemy import Engine, create_engine


def database_url() -> str:
    """Return the SQLAlchemy URL in DATABASE_URL."""
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL is not set; see .env.example")
    return url


def create_engine_from_env() -> Engine:
    """Create an engine for the database in DATABASE_URL."""
    return create_engine(database_url())
