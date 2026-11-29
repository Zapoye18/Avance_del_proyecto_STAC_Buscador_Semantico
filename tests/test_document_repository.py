import pytest

from sqlalchemy.orm import Session

from app.database.base import Base
from app.database.connection import create_database_engine
from app.database.models import (
    Department,
    Document,
    Validation,
)
from app.repositories.documents import (
    DocumentFilters,
    DocumentRepository,
)


@pytest.fixture
def repository_data(tmp_path):
    """
    Crea una base temporal aislada con tres documentos.
    """

    engine = create_database_engine(
        tmp_path / "document_repository_test.sqlite3"
    )

    Base.metadata.create_all(engine)

    try:
        with Session(engine) as session:
            session.add_all([
                Department(
                    code="diseno",
                    name="Diseño",
                ),
                Department(
                    code="ingenieria",
                    name="Ingeniería",
                ),
            ])

            session.flush()

            documents = []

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
                        f"data/corpus/{department}/"
                        f"doc_{index}.txt"
                    ),
                    sha256=f"{index:064x}",
                    document_status="validated",
                    is_searchable=0,
                )

                session.add(document)
                session.flush()

                label = Validation(
                    document_id=document.id,
                    classification_id=None,
                    validated_department=department,
                    validation_type="initial_label",
                )

                session.add(label)
                documents.append(document)

            session.commit()

            repository = DocumentRepository(session)

            yield repository, documents

    finally:
        engine.dispose()


def test_get_document_by_id(repository_data):
    repository, documents = repository_data

    result = repository.get_by_id(
        documents[0].id
    )

    assert result is not None
    assert result.id == documents[0].id


def test_get_document_by_source_key(repository_data):
    repository, documents = repository_data

    result = repository.get_by_source_key(
        "initial_corpus",
        "diseno/doc_1.txt",
    )

    assert result is not None
    assert result.id == documents[0].id


def test_list_documents_with_pagination(repository_data):
    repository, _ = repository_data

    first_page = repository.list_documents(
        limit=2,
        offset=0,
    )

    second_page = repository.list_documents(
        limit=2,
        offset=2,
    )

    assert len(first_page) == 2
    assert len(second_page) == 1

    ids_first = {doc.id for doc in first_page}
    ids_second = {doc.id for doc in second_page}

    assert ids_first.isdisjoint(ids_second)


def test_filter_by_department(repository_data):
    repository, _ = repository_data

    results = repository.list_documents(
        filters=DocumentFilters(
            department="diseno",
        )
    )

    assert len(results) == 2

    assert repository.count_documents(
        filters=DocumentFilters(
            department="ingenieria",
        )
    ) == 1


def test_get_initial_label(repository_data):
    repository, documents = repository_data

    label = repository.get_initial_label(
        documents[2].id
    )

    assert label is not None
    assert label.validation_type == "initial_label"
    assert label.validated_department == "ingenieria"
    assert label.classification_id is None


def test_count_documents(repository_data):
    repository, _ = repository_data

    assert repository.count_documents() == 3

    assert repository.count_documents(
        filters=DocumentFilters(
            source="user_upload",
        )
    ) == 0


def test_invalid_pagination(repository_data):
    repository, _ = repository_data

    with pytest.raises(ValueError):
        repository.list_documents(limit=0)

    with pytest.raises(ValueError):
        repository.list_documents(limit=101)

    with pytest.raises(ValueError):
        repository.list_documents(offset=-1)
