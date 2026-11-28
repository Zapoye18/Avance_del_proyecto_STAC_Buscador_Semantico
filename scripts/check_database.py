
from pathlib import Path

from app.database.connection import (
    check_database_connection,
)


def main():
    print("\n=== VERIFICACIÓN SQLITE ===")

    result = check_database_connection()

    for key, value in result.items():
        print(f"{key}: {value}")

    database_path = Path(result["path"])

    if not database_path.is_file():
        raise RuntimeError(
            "La base de datos no fue creada."
        )

    if not result["foreign_keys_enabled"]:
        raise RuntimeError(
            "Las claves foráneas no están habilitadas."
        )

    print("\nDAT-02.1: PASS")


if __name__ == "__main__":
    main()
