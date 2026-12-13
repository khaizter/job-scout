from sqlalchemy import Engine, text


def test_connects_to_local_postgres(migrated_engine: Engine) -> None:
    with migrated_engine.connect() as connection:
        version = connection.execute(text("SHOW server_version")).scalar_one()
    assert str(version).startswith("17")
