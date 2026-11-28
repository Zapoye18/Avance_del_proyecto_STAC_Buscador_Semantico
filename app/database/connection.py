import os
from pathlib import Path

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker


PROJECT_ROOT = Path(__file__).resolve().parents[2]

DEFAULT_DATABASE_PATH = (
    PROJECT_ROOT / "data" / "db" / "norte_ludico.sqlite3"
)


def get_database_path() -> Path:
    """
    Obtiene la ruta de SQLite desde la configuración.

    Si DATABASE_PATH no está definida,
    utiliza la ubicación predeterminada.
    """
    configured = os.getenv("DATABASE_PATH")

    if configured:
        return Path(configured).expanduser().resolve()

    return DEFAULT_DATABASE_PATH.resolve()


def create_database_engine(database_path=None) -> Engine:
    """
    Configura el motor SQLAlchemy para SQLite.

    No crea las tablas de la aplicación.
    """
    path = (
        Path(database_path).resolve()
        if database_path is not None
        else get_database_path()
    )

    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    engine = create_engine(
        f"sqlite+pysqlite:///{path.as_posix()}",
        connect_args={
            "timeout": 15,
        },
        pool_pre_ping=True,
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(dbapi_connection, connection_record):
        """
        Activa la integridad referencial
        en cada conexión SQLite.
        """
        cursor = dbapi_connection.cursor()

        try:
            cursor.execute("PRAGMA foreign_keys=ON")
        finally:
            cursor.close()

    return engine


engine = create_database_engine()

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    expire_on_commit=False,
)


def get_db():
    """
    Generador de sesiones para FastAPI.

    Se utilizará en DAT-02.4.
    """
    session = SessionLocal()

    try:
        yield session
    finally:
        session.close()


def check_database_connection() -> dict:
    """
    Verifica la conexión y las claves foráneas.
    """
    with engine.connect() as connection:
        result = connection.execute(
            text("SELECT sqlite_version()")
        )

        sqlite_version = result.scalar_one()

        fk_result = connection.execute(
            text("PRAGMA foreign_keys")
        )

        foreign_keys = fk_result.scalar_one()

    return {
        "database": "sqlite",
        "connected": True,
        "sqlite_version": sqlite_version,
        "foreign_keys_enabled": foreign_keys == 1,
        "path": str(get_database_path()),
    }
