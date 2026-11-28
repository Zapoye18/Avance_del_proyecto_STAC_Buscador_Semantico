from sqlalchemy import text

from app.database.connection import (
    create_database_engine,
)


def test_sqlite_connection(tmp_path):
    database_path = (
        tmp_path / "test_database.sqlite3"
    )

    engine = create_database_engine(
        database_path
    )

    try:
        with engine.connect() as connection:
            result = connection.execute(
                text("SELECT 1")
            )

            assert result.scalar_one() == 1

        assert database_path.is_file()

    finally:
        engine.dispose()


def test_foreign_keys_enabled(tmp_path):
    database_path = (
        tmp_path / "foreign_keys.sqlite3"
    )

    engine = create_database_engine(
        database_path
    )

    try:
        with engine.connect() as connection:
            result = connection.execute(
                text("PRAGMA foreign_keys")
            )

            assert result.scalar_one() == 1

    finally:
        engine.dispose()
