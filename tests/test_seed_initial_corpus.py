import pytest

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.base import Base
from app.database.connection import create_database_engine
from app.database.models import Department, Document, Validation

from scripts.seed_initial_corpus import (
    DEPARTMENTS,
    inspect_database,
    seed_corpus,
)


@pytest.fixture
def db_session(tmp_path):
    """Base SQLite independiente de la base del proyecto."""

    engine = create_database_engine(
        tmp_path / "seed_test.sqlite3"
    )

    Base.metadata.create_all(engine)

    try:
        with Session(engine) as session:
            yield session
    finally:
        engine.dispose()


@pytest.fixture
def sample_inventory():
    """Dos documentos representativos del corpus."""

    return [
        {
            "department_code": "diseno",
            "department_name": "Diseño",
            "original_filename": "DIS_01.txt",
            "title": "Documento de diseño",
            "source_key": "diseno/DIS_01.txt",
            "storage_path": "data/corpus/diseno/DIS_01.txt",
            "sha256": "a" * 64,
        },
        {
            "department_code": "ingenieria",
            "department_name": "Ingeniería",
            "original_filename": "ING_01.txt",
            "title": "Documento de ingeniería",
            "source_key": "ingenieria/ING_01.txt",
            "storage_path": "data/corpus/ingenieria/ING_01.txt",
            "sha256": "b" * 64,
        },
    ]


def count_records(session, model):
    return session.scalar(
        select(func.count()).select_from(model)
    )


def test_initial_plan(db_session, sample_inventory):
    """Detecta correctamente los registros pendientes."""

    plan = inspect_database(
        db_session, sample_inventory
    )

    assert plan == {
        "departments": 6,
        "documents": 2,
        "labels": 2,
    }


def test_seed_registers_documents_and_labels(
    db_session, sample_inventory
):
    """Registra documentos y etiquetas sin predicciones."""

    seed_corpus(db_session, sample_inventory)
    db_session.commit()

    assert count_records(db_session, Department) == 6
    assert count_records(db_session, Document) == 2
    assert count_records(db_session, Validation) == 2

    documents = db_session.scalars(
        select(Document)
    ).all()

    assert all(
        doc.source == "initial_corpus"
        for doc in documents
    )

    assert all(
        doc.is_searchable == 0
        for doc in documents
    )

    labels = db_session.scalars(
        select(Validation)
    ).all()

    assert all(
        label.validation_type == "initial_label"
        and label.classification_id is None
        for label in labels
    )

    actual_labels = {
        label.validated_department
        for label in labels
    }

    assert actual_labels == {
        "diseno",
        "ingenieria",
    }


def test_seed_is_idempotent(
    db_session, sample_inventory
):
    """Una segunda ejecución no genera duplicados."""

    seed_corpus(db_session, sample_inventory)
    db_session.commit()

    seed_corpus(db_session, sample_inventory)
    db_session.commit()

    assert count_records(db_session, Department) == 6
    assert count_records(db_session, Document) == 2
    assert count_records(db_session, Validation) == 2

    plan = inspect_database(
        db_session, sample_inventory
    )

    assert plan == {
        "departments": 0,
        "documents": 0,
        "labels": 0,
    }


def test_detect_modified_document(
    db_session, sample_inventory
):
    """Detecta cambios en el hash del documento."""

    seed_corpus(db_session, sample_inventory)
    db_session.commit()

    modified_inventory = [
        dict(item)
        for item in sample_inventory
    ]

    modified_inventory[0]["sha256"] = "c" * 64

    with pytest.raises(
        RuntimeError,
        match="difiere",
    ):
        inspect_database(
            db_session, modified_inventory
        )


def test_department_catalog_matches_design():
    """Verifica los seis departamentos definidos."""

    assert set(DEPARTMENTS) == {
        "audiovisual",
        "calidad",
        "diseno",
        "ingenieria",
        "negocio",
        "operacion",
    }
