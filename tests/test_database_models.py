from sqlalchemy import CheckConstraint, UniqueConstraint
from sqlalchemy import ForeignKeyConstraint

from app.database.base import Base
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

# TABLAS ESPERADAS
EXPECTED_TABLES = {
    "departments",
    "documents",
    "model_versions",
    "classifications",
    "validations",
    "search_queries",
    "search_results",
    "audit_events",
}

# 1. PRUEBAS GENERALES
def test_tables_registered():
    """Verifica que las ocho tablas estén registradas."""

    tables = set(Base.metadata.tables)

    assert tables == EXPECTED_TABLES


def test_models_are_registered():
    """Verifica los nombres de los modelos principales."""

    assert Department.__tablename__ == "departments"
    assert Document.__tablename__ == "documents"
    assert ModelVersion.__tablename__ == "model_versions"
    assert Classification.__tablename__ == "classifications"

    assert Validation.__tablename__ == "validations"
    assert SearchQuery.__tablename__ == "search_queries"
    assert SearchResult.__tablename__ == "search_results"
    assert AuditEvent.__tablename__ == "audit_events"


# 2. PRUEBAS DE DOCUMENTS
def test_documents_primary_key():
    """Verifica la clave primaria de documents."""

    table = Document.__table__

    primary_keys = {
        column.name
        for column in table.primary_key.columns
    }

    assert primary_keys == {"id"}


def test_documents_have_constraints():
    """Verifica las restricciones CHECK de documents."""

    table = Document.__table__

    checks = [
        constraint
        for constraint in table.constraints
        if isinstance(constraint, CheckConstraint)
    ]

    assert len(checks) == 3

# 3. PRUEBAS DE CLASSIFICATIONS
def test_classification_foreign_keys():
    """Verifica las claves foráneas de classifications."""

    table = Classification.__table__

    references = {
        fk.target_fullname
        for fk in table.foreign_keys
    }

    assert references == {
        "documents.id",
        "model_versions.id",
        "departments.code",
    }

# 4. PRUEBAS DE VALIDATIONS
def test_validation_foreign_keys():
    """Verifica las claves foráneas de validations."""

    references = {
        fk.target_fullname
        for fk in Validation.__table__.foreign_keys
    }

    assert references == {
        "documents.id",
        "classifications.id",
        "classifications.document_id",
        "departments.code",
    }

# 5. PRUEBAS DE SEARCH_QUERIES
def test_search_query_checks():
    """Verifica las restricciones de las consultas."""

    checks = [
        constraint
        for constraint in SearchQuery.__table__.constraints
        if isinstance(constraint, CheckConstraint)
    ]

    assert len(checks) == 2

# 6. PRUEBAS DE SEARCH_RESULTS
def test_search_result_foreign_keys():
    """Verifica las claves foráneas de los resultados."""

    references = {
        fk.target_fullname
        for fk in SearchResult.__table__.foreign_keys
    }

    assert references == {
        "search_queries.id",
        "documents.id",
    }


def test_search_result_unique_constraints():
    """
    Verifica que no existan posiciones ni documentos
    duplicados dentro de una misma consulta.
    """

    constraints = [
        constraint
        for constraint in SearchResult.__table__.constraints
        if isinstance(constraint, UniqueConstraint)
    ]

    column_sets = {
        frozenset(
            column.name
            for column in constraint.columns
        )
        for constraint in constraints
    }

    assert frozenset({
        "search_query_id",
        "rank_position",
    }) in column_sets

    assert frozenset({
        "search_query_id",
        "document_id",
    }) in column_sets


def test_search_result_checks():
    """
    Verifica que existan restricciones
    para posición y similitud.
    """

    checks = [
        constraint
        for constraint in SearchResult.__table__.constraints
        if isinstance(constraint, CheckConstraint)
    ]

    assert len(checks) == 2

# 7. PRUEBAS DE AUDIT_EVENTS
def test_audit_table_registered():
    """Verifica que exista el modelo de auditoría."""

    assert AuditEvent.__tablename__ == "audit_events"

def test_validation_classification_matches_document():
    constraints = [
        constraint
        for constraint in Validation.__table__.constraints
        if isinstance(constraint, ForeignKeyConstraint)
    ]

    assert any(
        {
            column.name
            for column in constraint.columns
        } == {"classification_id", "document_id"}
        and {
            element.target_fullname
            for element in constraint.elements
        } == {
            "classifications.id",
            "classifications.document_id",
        }
        for constraint in constraints
    )