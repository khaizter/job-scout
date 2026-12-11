from sqlalchemy import text

from job_scout.database import create_engine_from_env


def test_connects_to_local_postgres() -> None:
    engine = create_engine_from_env("TEST_DATABASE_URL")
    with engine.connect() as connection:
        version = connection.execute(text("SHOW server_version")).scalar_one()
    assert str(version).startswith("17")
