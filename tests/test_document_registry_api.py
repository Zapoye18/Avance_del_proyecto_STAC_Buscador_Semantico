from uuid import uuid4

import pytest

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.main import app
from app.database.base import Base
from app.database.connection import (
    create_database_engine,
    get_db,
)
from app.database.models import (
    Department,
    Document,
    Validation,
)


@pytest.fixture
def client_with_documents(tmp_path):
    database_path = tmp_path / "registry_api_test.sqlite3"

    engine = create_database_engine(database_path)
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        session.add_all([
            Department(code="diseno", name="Diseño"),
            Department(code="ingenieria", name="Ingeniería"),
        ])
        session.flush()

        document_ids = []

        for index, department in enumerate(
            ["diseno", "diseno", "ingenieria"],
            start=1,
        ):
            document = Document(
                original_filename=f"doc_{index}.txt",
                title=f"Documento {index}",
                source="initial_corpus",
                source_key=f"{department}/doc_{index}.txt",
                storage_path=(
                    f"data/corpus/{department}/doc_{index}.txt"
                ),
                sha256=f"{index:064x}",
                document_status="validated",
                is_searchable=0,
            )

            session.add(document)
            session.flush()

            session.add(
                Validation(
                    document_id=document.id,
                    classification_id=None,
                    validated_department=department,
                    validation_type="initial_label",
                )
            )

            document_ids.append(document.id)

        session.commit()

    def override_get_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db

    try:
        with TestClient(app) as client:
            yield client, document_ids
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def test_list_registered_documents(client_with_documents):
    client, _ = client_with_documents

    response = client.get("/registry/documents")

    assert response.status_code == 200

    data = response.json()

    assert data["total"] == 3
    assert len(data["documents"]) == 3
    assert data["limit"] == 20
    assert data["offset"] == 0


def test_registry_document_identity(client_with_documents):
    client, document_ids = client_with_documents

    response = client.get(
        f"/registry/documents/{document_ids[0]}"
    )

    assert response.status_code == 200

    data = response.json()

    assert data["id"] == document_ids[0]
    assert data["source"] == "initial_corpus"
    assert data["department"] == "diseno"
    assert data["original_filename"] == "doc_1.txt"
    assert data["source_key"] == "diseno/doc_1.txt"


def test_filter_registered_documents(client_with_documents):
    client, _ = client_with_documents

    response = client.get(
        "/registry/documents",
        params={"department": "ingenieria"},
    )

    assert response.status_code == 200

    data = response.json()

    assert data["total"] == 1
    assert len(data["documents"]) == 1
    assert data["documents"][0]["department"] == "ingenieria"


def test_registry_pagination(client_with_documents):
    client, _ = client_with_documents

    response = client.get(
        "/registry/documents",
        params={"limit": 2, "offset": 2},
    )

    assert response.status_code == 200

    data = response.json()

    assert data["total"] == 3
    assert len(data["documents"]) == 1


def test_registry_invalid_limit(client_with_documents):
    client, _ = client_with_documents

    response = client.get(
        "/registry/documents",
        params={"limit": 0},
    )

    assert response.status_code == 422


def test_registry_missing_document(client_with_documents):
    client, _ = client_with_documents

    response = client.get(
        f"/registry/documents/{uuid4()}"
    )

    assert response.status_code == 404

# DAT-03.4A - PRUEBAS DE CARGA PERSISTENTE
from pathlib import Path
import hashlib


def test_upload_txt_persists_file_and_metadata(
    client_with_documents,
    tmp_path,
    monkeypatch,
):
    client, _ = client_with_documents

    uploads_dir = tmp_path / "uploads"

    monkeypatch.setenv(
        "DOCUMENTS_DIR",
        str(uploads_dir),
    )

    contents = b"Documento de prueba de Norte Ludico AI."

    response = client.post(
        "/registry/documents",
        files={
            "file": (
                "nuevo_documento.txt",
                contents,
                "text/plain",
            )
        },
    )

    assert response.status_code == 201

    data = response.json()

    assert data["original_filename"] == "nuevo_documento.txt"
    assert data["source"] == "user_upload"
    assert data["document_status"] == "pending"
    assert data["is_searchable"] == 0
    assert data["department"] is None

    assert data["sha256"] == hashlib.sha256(
        contents
    ).hexdigest()

    physical_path = uploads_dir / f"{data['id']}.txt"

    assert physical_path.is_file()
    assert physical_path.read_bytes() == contents

    # Confirmar que se puede recuperar desde SQLite.
    lookup = client.get(
        f"/registry/documents/{data['id']}"
    )

    assert lookup.status_code == 200
    assert lookup.json()["id"] == data["id"]


def test_upload_rejects_non_txt(client_with_documents):
    client, _ = client_with_documents

    response = client.post(
        "/registry/documents",
        files={
            "file": (
                "imagen.png",
                b"contenido",
                "image/png",
            )
        },
    )

    assert response.status_code == 415


def test_upload_rejects_invalid_encoding(
    client_with_documents,
):
    client, _ = client_with_documents

    response = client.post(
        "/registry/documents",
        files={
            "file": (
                "invalido.txt",
                b"\xff\xfe\xfa",
                "text/plain",
            )
        },
    )

    assert response.status_code == 422


def test_upload_rejects_oversized_document(
    client_with_documents,
):
    client, _ = client_with_documents

    response = client.post(
        "/registry/documents",
        files={
            "file": (
                "grande.txt",
                b"a" * (2 * 1024 * 1024 + 1),
                "text/plain",
            )
        },
    )

    assert response.status_code == 413


# DAT-03.4B - PRUEBAS DE CLASIFICACION POR UUID
def test_classify_registered_document(
    client_with_documents,
    tmp_path,
    monkeypatch,
):
    from app import document_registry_api

    client, _ = client_with_documents

    uploads_dir = tmp_path / "uploads"
    monkeypatch.setenv(
        "DOCUMENTS_DIR",
        str(uploads_dir),
    )

    # Primero registramos un documento real.
    upload = client.post(
        "/registry/documents",
        files={
            "file": (
                "prueba_clasificacion.txt",
                b"Documento tecnico de integracion de software.",
                "text/plain",
            )
        },
    )

    assert upload.status_code == 201

    document_id = upload.json()["id"]

    # Simulamos solamente la salida del clasificador.
    # Las pruebas propias de SVM siguen separadas.
    def fake_classify_document(path):
        assert path.is_file()

        return {
            "predicted_department": "ingenieria",
            "model": "svm_v1",
        }

    monkeypatch.setattr(
        document_registry_api,
        "classify_document",
        fake_classify_document,
    )

    response = client.post(
        f"/registry/documents/{document_id}/classify"
    )

    assert response.status_code == 200

    data = response.json()

    assert data["document_id"] == document_id
    assert data["predicted_department"] == "ingenieria"
    assert data["model"] == "svm_v1"
    assert data["persisted"] is False


def test_classify_missing_document(
    client_with_documents,
):
    from uuid import uuid4

    client, _ = client_with_documents

    response = client.post(
        f"/registry/documents/{uuid4()}/classify"
    )

    assert response.status_code == 404


def test_classify_rejects_initial_corpus(
    client_with_documents,
):
    client, document_ids = client_with_documents

    response = client.post(
        f"/registry/documents/{document_ids[0]}/classify"
    )

    assert response.status_code == 409


def test_classify_rejects_modified_file(
    client_with_documents,
    tmp_path,
    monkeypatch,
):
    client, _ = client_with_documents

    uploads_dir = tmp_path / "uploads"

    monkeypatch.setenv(
        "DOCUMENTS_DIR",
        str(uploads_dir),
    )

    upload = client.post(
        "/registry/documents",
        files={
            "file": (
                "integridad.txt",
                b"contenido original",
                "text/plain",
            )
        },
    )

    assert upload.status_code == 201

    document_id = upload.json()["id"]

    # Simular alteración del archivo después del registro.
    physical_path = uploads_dir / f"{document_id}.txt"

    physical_path.write_bytes(
        b"contenido alterado"
    )

    response = client.post(
        f"/registry/documents/{document_id}/classify"
    )

    assert response.status_code == 409

# DAT-03.4C - PRUEBAS DE PERSISTENCIA SVM
def test_classification_is_saved(
    client_with_documents,
    tmp_path,
    monkeypatch,
):
    from app import document_registry_api
    from app import classification as classification_module

    client, _ = client_with_documents

    monkeypatch.setenv(
        "DOCUMENTS_DIR",
        str(tmp_path / "uploads"),
    )

    # Artefacto simulado para identificar la version.
    model_file = tmp_path / "svm_v1.joblib"
    model_file.write_bytes(b"modelo-de-prueba")

    monkeypatch.setattr(
        classification_module,
        "MODEL_PATH",
        model_file,
    )

    upload = client.post(
        "/registry/documents",
        files={
            "file": (
                "nuevo.txt",
                b"Documento tecnico sobre software.",
                "text/plain",
            )
        },
    )

    assert upload.status_code == 201
    document_id = upload.json()["id"]

    def fake_classify_document(path):
        return {
            "predicted_department": "ingenieria",
            "model": "svm_v1",
        }

    monkeypatch.setattr(
        document_registry_api,
        "classify_document",
        fake_classify_document,
    )

    response = client.post(
        f"/registry/documents/{document_id}/classifications"
    )

    assert response.status_code == 201

    saved = response.json()

    assert saved["document_id"] == document_id
    assert saved["predicted_department"] == "ingenieria"
    assert saved["model"] == "svm_v1"
    assert saved["persisted"] is True
    assert saved["classification_id"]

    # Consultar la prediccion desde una solicitud nueva.
    history = client.get(
        f"/registry/documents/{document_id}/classifications"
    )

    assert history.status_code == 200
    assert len(history.json()) == 1
    assert (
        history.json()[0]["classification_id"]
        == saved["classification_id"]
    )


def test_classification_history_is_empty(
    client_with_documents,
):
    client, document_ids = client_with_documents

    response = client.get(
        f"/registry/documents/{document_ids[0]}/classifications"
    )

    assert response.status_code == 200
    assert response.json() == []


def test_classification_history_document_not_found(
    client_with_documents,
):
    from uuid import uuid4

    client, _ = client_with_documents

    response = client.get(
        f"/registry/documents/{uuid4()}/classifications"
    )

    assert response.status_code == 404

