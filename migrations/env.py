from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.database.base import Base
from app.database.connection import get_database_path

# Importar los modelos para registrar todas las tablas.
import app.database.models  # noqa: F401


config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)


target_metadata = Base.metadata


def get_database_url():
    database_path = get_database_path()

    return (
        f"sqlite+pysqlite:///"
        f"{database_path.as_posix()}"
    )


def run_migrations_offline():
    """
    Genera SQL sin abrir una conexión.
    """

    context.configure(
        url=get_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={
            "paramstyle": "named",
        },
        render_as_batch=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    """
    Ejecuta migraciones sobre SQLite.
    """

    configuration = config.get_section(
        config.config_ini_section,
        {}
    )

    configuration["sqlalchemy.url"] = (
        get_database_url()
    )

    connectable = engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        connect_args={"timeout": 15},
    )

    with connectable.connect() as connection:

        # Habilitar claves foráneas en SQLite.
        from sqlalchemy import event

        # PRAGMA requiere ejecutarse fuera de una
        # transacción activa.
        connection.exec_driver_sql(
            "PRAGMA foreign_keys=ON"
        )

        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            render_as_batch=True,
        )

        with context.begin_transaction():
            context.run_migrations()

    connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
