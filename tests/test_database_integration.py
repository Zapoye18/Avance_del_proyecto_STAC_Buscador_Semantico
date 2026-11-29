from uuid import uuid4

import pytest

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.base import Base
from app.database.connection import create_database_engine
from app.database.models import (
    Department,
    Document,
    ModelVersion,
    Classification,
    Validation,
    SearchQuery,
    SearchResult,
    AuditEvent,
)

# BASE DE DATOS TEMPORAL

@pytest.fixture
def db(tmp_path):
    """
    Crea una base SQLite temporal por prueba.
    No utiliza la base principal del proyecto.
    """
    database_path = tmp_path / "integration_test.sqlite3"
    engine = create_database_engine(database_path)

    # Solo para pruebas: el esquema de producción
    # se administra mediante Alembic.
    Base.metadata.create_all(engine)

    try:
        with Session(engine) as session:
            yield session, engine, database_path
    finally:
        engine.dispose()


# DATOS DE PRUEBA

def create_department(session, code="ingenieria"):
    department = Department(
        code=code,
        name=code.capitalize(),
    )
    session.add(department)
    session.flush()
    return department


def create_document(session, filename="documento.txt"):
    document = Document(
        original_filename=filename,
        title=f"Documento {filename}",
        source="user_upload",
        source_key=str(uuid4()),
        storage_path=f"data/documents/{uuid4()}.txt",
        sha256="a" * 64,
        document_status="pending",
        is_searchable=0,
    )
    session.add(document)
    session.flush()
    return document


def create_model_version(session):
    model = ModelVersion(
        model_name=f"svm_test_{uuid4().hex[:8]}",
        algorithm="LinearSVC",
        artifact_path="models/classifier/svm_v1.joblib",
        config_json="{}",
    )
    session.add(model)
    session.flush()
    return model


def create_classification(session, document, model, department):
    classification = Classification(
        document_id=document.id,
        model_version_id=model.id,
        predicted_department=department.code,
    )
    session.add(classification)
    session.flush()
    return classification

# 1. CONEXION Y CLAVES FORANEAS
def test_foreign_keys_enabled(db):
    session, _, _ = db

    result = session.execute(
        text("PRAGMA foreign_keys")
    ).scalar_one()

    assert result == 1

# 2. INSERCION DE DOCUMENTOS
def test_insert_department_and_document(db):
    session, _, _ = db

    department = create_department(session)
    document = create_document(session)

    session.commit()

    assert session.get(Department, department.code) is not None
    assert session.get(Document, document.id) is not None

# 3. CLASIFICACION
def test_insert_classification(db):
    session, _, _ = db

    department = create_department(session)
    document = create_document(session)
    model = create_model_version(session)

    classification = create_classification(
        session, document, model, department
    )

    session.commit()

    saved = session.get(Classification, classification.id)

    assert saved.document_id == document.id
    assert saved.model_version_id == model.id
    assert saved.predicted_department == department.code

# 4. VALIDACION HUMANA CORRECTA
def test_valid_classification_validation(db):
    session, _, _ = db

    department = create_department(session)
    document = create_document(session)
    model = create_model_version(session)

    classification = create_classification(
        session, document, model, department
    )

    validation = Validation(
        document_id=document.id,
        classification_id=classification.id,
        validated_department=department.code,
        validation_type="confirmed",
        validator_id="tester",
    )

    session.add(validation)
    session.commit()

    saved = session.get(Validation, validation.id)

    assert saved.classification_id == classification.id
    assert saved.document_id == document.id

# 5. VALIDACION DE OTRO DOCUMENTO
def test_reject_validation_for_different_document(db):
    session, _, _ = db

    department = create_department(session)
    document_a = create_document(session, "a.txt")
    document_b = create_document(session, "b.txt")
    model = create_model_version(session)

    classification = create_classification(
        session, document_a, model, department
    )

    # La clasificacion pertenece a A,
    # pero intentamos validarla como documento B.
    validation = Validation(
        document_id=document_b.id,
        classification_id=classification.id,
        validated_department=department.code,
        validation_type="confirmed",
    )

    session.add(validation)

    with pytest.raises(IntegrityError):
        session.flush()

    session.rollback()

# 6. RESTRICCIONES DE DOCUMENTOS
def test_reject_invalid_document_source(db):
    session, _, _ = db

    document = Document(
        original_filename="invalido.txt",
        title="Documento invalido",
        source="fuente_inexistente",
        storage_path="data/documents/invalido.txt",
        sha256="b" * 64,
        document_status="pending",
        is_searchable=0,
    )

    session.add(document)

    with pytest.raises(IntegrityError):
        session.flush()

    session.rollback()

# 7. CONSULTAS, RESULTADOS Y AUDITORIA
def test_search_and_audit_records(db):
    session, _, _ = db

    document = create_document(session)

    query = SearchQuery(
        query_text="animacion de personajes",
        top_k=5,
        result_count=1,
        index_version="test_index_v1",
    )

    session.add(query)
    session.flush()

    result = SearchResult(
        search_query_id=query.id,
        document_id=document.id,
        rank_position=1,
        similarity_score=0.85,
    )

    audit = AuditEvent(
        actor_id="tester",
        action="search",
        entity_type="search_query",
        entity_id=query.id,
        details_json='{"source":"integration_test"}',
    )

    session.add_all([result, audit])
    session.commit()

    assert session.get(SearchQuery, query.id) is not None
    assert session.get(SearchResult, result.id) is not None
    assert session.get(AuditEvent, audit.id) is not None

# 8. PERSISTENCIA EN ARCHIVO SQLITE
def test_persistence_after_reconnecting(db):
    session, engine, database_path = db

    department = create_department(session, "calidad")
    document = create_document(session, "persistente.txt")

    session.commit()

    document_id = document.id
    department_code = department.code
    # Cerrar la sesion antes de abrir otra conexion.
    session.close()

    # Crear otro motor conectado al mismo archivo.
    second_engine = create_database_engine(database_path)

    try:
        with Session(second_engine) as second_session:
            saved_document = second_session.get(
                Document, document_id
            )

            saved_department = second_session.get(
                Department, department_code
            )

            assert saved_document is not None
            assert saved_department is not None

            assert (
                saved_document.original_filename
                == "persistente.txt"
            )
    finally:
        second_engine.dispose()

# 9. RECHAZAR CLASIFICACION SIN DOCUMENTO
def test_reject_classification_without_document(db):
    session, _, _ = db

    department = create_department(session)
    model = create_model_version(session)

    classification = Classification(
        document_id=str(uuid4()),
        model_version_id=model.id,
        predicted_department=department.code,
    )

    session.add(classification)

    with pytest.raises(IntegrityError):
        session.flush()

    session.rollback()

# 10. RECHAZAR TOP_K INVALIDO
def test_reject_invalid_top_k(db):
    session, _, _ = db

    query = SearchQuery(
        query_text="personajes",
        top_k=0,
        result_count=0,
        index_version="test_index_v1",
    )

    session.add(query)

    with pytest.raises(IntegrityError):
        session.flush()

    session.rollback()

# 11. RECHAZAR SIMILITUD FUERA DE RANGO
def test_reject_invalid_similarity(db):
    session, _, _ = db

    document = create_document(session)

    query = SearchQuery(
        query_text="animacion",
        top_k=5,
        result_count=1,
        index_version="test_index_v1",
    )

    session.add(query)
    session.flush()

    result = SearchResult(
        search_query_id=query.id,
        document_id=document.id,
        rank_position=1,
        similarity_score=1.5,
    )

    session.add(result)

    with pytest.raises(IntegrityError):
        session.flush()

    session.rollback()

# 12. RECHAZAR POSICIONES DUPLICADAS
def test_reject_duplicate_search_rank(db):
    session, _, _ = db

    document_a = create_document(session, "a.txt")
    document_b = create_document(session, "b.txt")

    query = SearchQuery(
        query_text="diseño de videojuegos",
        top_k=5,
        result_count=2,
        index_version="test_index_v1",
    )

    session.add(query)
    session.flush()

    result_a = SearchResult(
        search_query_id=query.id,
        document_id=document_a.id,
        rank_position=1,
        similarity_score=0.90,
    )

    result_b = SearchResult(
        search_query_id=query.id,
        document_id=document_b.id,
        rank_position=1,
        similarity_score=0.80,
    )

    session.add_all([result_a, result_b])

    with pytest.raises(IntegrityError):
        session.flush()

    session.rollback()

