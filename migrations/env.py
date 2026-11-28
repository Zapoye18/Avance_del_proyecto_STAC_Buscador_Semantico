from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, event
from sqlalchemy.pool import NullPool

from app.database.base import Base
from app.database.connection import get_database_path

# Importa todos los modelos para registrar sus tablas.
import app.database.models  # noqa: F401


config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def get_database_url() -> str:
    database_path = get_database_path()
    return f"sqlite+pysqlite:///{database_path.as_posix()}"


def run_migrations_offline() -> None:
    """Generar SQL de migraciones sin conexión."""

    context.configure(
        url=get_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Ejecutar migraciones usando una conexión SQLite."""

    engine = create_engine(
        get_database_url(),
        poolclass=NullPool,
        connect_args={"timeout": 15},
    )

    @event.listens_for(engine, "connect")
    def enable_sqlite_foreign_keys(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys=ON")
        finally:
            cursor.close()

    try:
        with engine.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                compare_type=True,
                render_as_batch=True,
            )

            with context.begin_transaction():
                context.run_migrations()

            # SQLite puede manejar DDL fuera de transacciones.
            # Confirmamos cualquier cambio de versión pendiente.
            connection.commit()

    finally:
        engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()

