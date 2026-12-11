"""Database connection settings, read from the environment."""

import os

from sqlalchemy import Engine, create_engine


def database_url(variable: str = "DATABASE_URL") -> str:
    """Return the SQLAlchemy URL stored in the given environment variable."""
    url = os.environ.get(variable)
    if not url:
        raise RuntimeError(f"{variable} is not set; see .env.example")
    return url


def create_engine_from_env(variable: str = "DATABASE_URL") -> Engine:
    """Create an engine for the database named by the given environment variable."""
    return create_engine(database_url(variable))
