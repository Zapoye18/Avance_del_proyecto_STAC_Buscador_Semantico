from app.search import (
    DocumentSearchIndex,
    SearchDocument,
)

from pathlib import Path
from uuid import uuid4

from sqlalchemy.orm import Session

from app.database.base import Base
from app.database.connection import create_database_engine
from app.database.models import (
    Department,
    Document,
    ModelVersion,
    Classification,
)
from app.search import load_registered_uploads


def create_test_index():
    documents = [
        SearchDocument(
            document_id="DOC-001",
            filename="servidores.txt",
            department="ingenieria",
            title="Problemas del servidor",
            text=(
                "Problemas de latencia en el "
                "servidor de matchmaking."
            ),
        ),

        SearchDocument(
            document_id="DOC-002",
            filename="animaciones.txt",
            department="audiovisual",
            title="Animaciones del personaje",
            text=(
                "Animaciones, texturas y "
                "efectos visuales."
            ),
        ),

        SearchDocument(
            document_id="DOC-003",
            filename="ventas.txt",
            department="negocio",
            title="Reporte comercial",
            text=(
                "Ventas, ingresos y "
                "retención de jugadores."
            ),
        ),
    ]

    return DocumentSearchIndex(documents)


def test_search_returns_relevant_document():
    index = create_test_index()

    results = index.search(
        "problemas de latencia del servidor",
        top_k=3,
    )

    assert results
    assert results[0]["document_id"] == "DOC-001"


def test_search_respects_top_k():
    index = create_test_index()

    results = index.search(
        "animaciones texturas efectos",
        top_k=1,
    )

    assert len(results) <= 1


def test_search_returns_no_duplicates():
    index = create_test_index()

    results = index.search(
        "servidor animaciones ventas",
        top_k=3,
    )

    ids = [
        result["document_id"]
        for result in results
    ]

    assert len(ids) == len(set(ids))


def test_search_empty_query():
    index = create_test_index()

    try:
        index.search("")
        assert False, "Debió rechazar la consulta"
    except ValueError:
        pass


def test_search_loads_classified_upload(
    tmp_path,
    monkeypatch,
):
    uploads_dir = tmp_path / "uploads"
    uploads_dir.mkdir()

    monkeypatch.setenv(
        "DOCUMENTS_DIR",
        str(uploads_dir),
    )

    engine = create_database_engine(
        tmp_path / "search_upload_test.sqlite3"
    )

    Base.metadata.create_all(engine)

    try:
        with Session(engine) as session:
            session.add(
                Department(
                    code="ingenieria",
                    name="Ingeniería",
                )
            )

            model = ModelVersion(
                model_name="svm_test",
                algorithm="LinearSVC",
                artifact_path="test.joblib",
                config_json="{}",
            )

            session.add(model)
            session.flush()

            document_id = str(uuid4())

            path = uploads_dir / f"{document_id}.txt"

            content = (
                "Título: Guía técnica de integración\n"
                "Documento sobre integración de software "
                "y control de versiones."
            )

            path.write_text(content, encoding="utf-8")

            import hashlib

            document = Document(
                id=document_id,
                original_filename="integracion.txt",
                title="Guía técnica de integración",
                source="user_upload",
                source_key=document_id,
                storage_path=f"data/documents/{document_id}.txt",
                sha256=hashlib.sha256(
                    path.read_bytes()
                ).hexdigest(),
                document_status="pending",
                is_searchable=1,
            )

            session.add(document)
            session.flush()

            session.add(
                Classification(
                    document_id=document.id,
                    model_version_id=model.id,
                    predicted_department="ingenieria",
                )
            )

            session.commit()

            uploaded = load_registered_uploads(session)

            assert len(uploaded) == 1
            assert uploaded[0].document_id == document_id
            assert uploaded[0].department == "ingenieria"

    finally:
        engine.dispose()


def test_search_excludes_unclassified_upload(
    tmp_path,
    monkeypatch,
):
    uploads_dir = tmp_path / "uploads"
    uploads_dir.mkdir()

    monkeypatch.setenv(
        "DOCUMENTS_DIR",
        str(uploads_dir),
    )

    engine = create_database_engine(
        tmp_path / "search_pending_test.sqlite3"
    )

    Base.metadata.create_all(engine)

    try:
        with Session(engine) as session:
            assert load_registered_uploads(session) == []

    finally:
        engine.dispose()
