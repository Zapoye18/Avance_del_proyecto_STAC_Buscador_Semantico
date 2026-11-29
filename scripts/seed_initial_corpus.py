
"""
Script para registrar el corpus inicial en la base de datos SQLite.
Uso:
    python scripts/seed_initial_corpus.py --check
    python scripts/seed_initial_corpus.py --apply
"""

import argparse
import hashlib
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.connection import engine
from app.database.models import (
    Department,
    Document,
    Validation,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
CORPUS_DIR = PROJECT_ROOT / "data" / "corpus"

DEPARTMENTS = {
    "audiovisual": "Audiovisual",
    "calidad": "Calidad",
    "diseno": "Diseño",
    "ingenieria": "Ingeniería",
    "negocio": "Negocio",
    "operacion": "Operación",
}

EXPECTED_PER_DEPARTMENT = 8


def build_inventory():
    """Inspecciona los archivos antes de escribir en SQLite."""

    if not CORPUS_DIR.is_dir():
        raise RuntimeError(
            f"No existe el directorio del corpus: {CORPUS_DIR}"
        )

    inventory = []

    for code, name in DEPARTMENTS.items():
        directory = CORPUS_DIR / code

        if not directory.is_dir():
            raise RuntimeError(
                f"Falta el departamento: {directory}"
            )

        files = sorted(directory.glob("*.txt"))

        if len(files) != EXPECTED_PER_DEPARTMENT:
            raise RuntimeError(
                f"{code}: se esperaban "
                f"{EXPECTED_PER_DEPARTMENT} documentos, "
                f"pero se encontraron {len(files)}"
            )

        for path in files:
            raw_content = path.read_bytes()

            # Comprobar que el corpus pueda leerse como UTF-8.
            raw_content.decode("utf-8-sig")

            relative_path = path.relative_to(PROJECT_ROOT)
            source_key = path.relative_to(CORPUS_DIR).as_posix()

            inventory.append({
                "department_code": code,
                "department_name": name,
                "original_filename": path.name,
                "title": path.stem.replace("_", " "),
                "source_key": source_key,
                "storage_path": relative_path.as_posix(),
                "sha256": hashlib.sha256(
                    raw_content
                ).hexdigest(),
            })

    if len(inventory) != 48:
        raise RuntimeError(
            f"Corpus incompleto: {len(inventory)}/48"
        )

    return inventory


def inspect_database(session, inventory):
    """Comprueba registros existentes y prepara el plan."""

    existing_departments = {
        department.code: department
        for department in session.scalars(
            select(Department)
        ).all()
    }

    existing_documents = {
        document.source_key: document
        for document in session.scalars(
            select(Document).where(
                Document.source == "initial_corpus"
            )
        ).all()
    }

    new_documents = 0
    new_labels = 0

    for item in inventory:
        document = existing_documents.get(
            item["source_key"]
        )

        if document is None:
            new_documents += 1
            new_labels += 1
            continue

        # Un archivo registrado no debe cambiar
        # silenciosamente su identidad ni contenido.
        if (
            document.storage_path != item["storage_path"]
            or document.sha256 != item["sha256"]
            or document.original_filename
            != item["original_filename"]
        ):
            raise RuntimeError(
                "El documento registrado difiere "
                "del archivo original: "
                f"{item['source_key']}"
            )

        initial_labels = session.scalars(
            select(Validation).where(
                Validation.document_id == document.id,
                Validation.validation_type == "initial_label",
            )
        ).all()

        if len(initial_labels) > 1:
            raise RuntimeError(
                "Existen etiquetas iniciales duplicadas: "
                f"{item['source_key']}"
            )

        if initial_labels:
            label = initial_labels[0]

            if (
                label.validated_department
                != item["department_code"]
                or label.classification_id is not None
            ):
                raise RuntimeError(
                    "Etiqueta inicial inconsistente: "
                    f"{item['source_key']}"
                )
        else:
            new_labels += 1

    new_departments = sum(
        code not in existing_departments
        for code in DEPARTMENTS
    )

    return {
        "departments": new_departments,
        "documents": new_documents,
        "labels": new_labels,
    }


def seed_corpus(session, inventory):
    """Registra departamentos, documentos y etiquetas."""

    for code, name in DEPARTMENTS.items():
        department = session.get(Department, code)

        if department is None:
            session.add(
                Department(code=code, name=name)
            )

    session.flush()

    for item in inventory:
        document = session.scalar(
            select(Document).where(
                Document.source == "initial_corpus",
                Document.source_key == item["source_key"],
            )
        )

        if document is None:
            document = Document(
                original_filename=item["original_filename"],
                title=item["title"],
                source="initial_corpus",
                source_key=item["source_key"],
                storage_path=item["storage_path"],
                sha256=item["sha256"],
                document_status="validated",
                # El índice se sincronizará después.
                is_searchable=0,
            )

            session.add(document)
            session.flush()

        initial_label = session.scalar(
            select(Validation).where(
                Validation.document_id == document.id,
                Validation.validation_type == "initial_label",
            )
        )

        if initial_label is None:
            session.add(
                Validation(
                    document_id=document.id,
                    classification_id=None,
                    validated_department=(
                        item["department_code"]
                    ),
                    validation_type="initial_label",
                    validator_id=None,
                )
            )


def main():
    parser = argparse.ArgumentParser()

    mode = parser.add_mutually_exclusive_group(
        required=True
    )

    mode.add_argument(
        "--check",
        action="store_true",
        help="Comprobar sin modificar la base de datos",
    )

    mode.add_argument(
        "--apply",
        action="store_true",
        help="Registrar el corpus en SQLite",
    )

    args = parser.parse_args()

    inventory = build_inventory()

    print(f"Documentos encontrados: {len(inventory)}")

    with Session(engine) as session:
        plan = inspect_database(session, inventory)

        print("Departamentos por crear:", plan["departments"])
        print("Documentos por crear:", plan["documents"])
        print("Etiquetas por crear:", plan["labels"])

        if args.check:
            print("CHECK PASS: no se realizaron cambios")
            return

        # Una sola transacción: todo o nada.
        with session.begin_nested():
            seed_corpus(session, inventory)

        session.commit()
        print("APPLY PASS: registro completado")


if __name__ == "__main__":
    main()
