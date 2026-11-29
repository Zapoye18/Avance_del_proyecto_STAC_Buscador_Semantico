
"""
Repositorio de documentos.
Operaciones de lectura sobre los registros SQLite.
No administra conexiones, transacciones ni archivos físicos.
"""

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.models import Document, Validation


@dataclass(frozen=True)
class DocumentFilters:
    source: str | None = None
    status: str | None = None
    department: str | None = None


class DocumentRepository:
    """
    Repositorio de lectura de documentos.

    La sesión SQLAlchemy es proporcionada por quien
    utiliza el repositorio.
    """

    def __init__(self, session: Session):
        self.session = session

    def get_by_id(self, document_id: str) -> Document | None:
        """Obtiene un documento mediante su UUID."""

        return self.session.get(Document, document_id)

    def get_by_source_key(
        self,
        source: str,
        source_key: str,
    ) -> Document | None:
        """
        Busca un documento por origen e identificador
        relativo dentro de ese origen.
        """

        statement = select(Document).where(
            Document.source == source,
            Document.source_key == source_key,
        )

        return self.session.scalar(statement)

    def get_initial_label(
        self,
        document_id: str,
    ) -> Validation | None:
        """
        Obtiene la etiqueta original del corpus.

        No se confunde con una predicción SVM
        ni con una validación humana posterior.
        """

        statement = select(Validation).where(
            Validation.document_id == document_id,
            Validation.validation_type == "initial_label",
        ).order_by(
            Validation.created_at.asc(),
            Validation.id.asc(),
        ).limit(1)

        return self.session.scalar(statement)

    def _filtered_statement(
        self,
        filters: DocumentFilters,
    ):
        """Construye una consulta con filtros opcionales."""

        statement = select(Document)

        if filters.source is not None:
            statement = statement.where(
                Document.source == filters.source
            )

        if filters.status is not None:
            statement = statement.where(
                Document.document_status == filters.status
            )

        if filters.department is not None:
            # Filtrar por etiqueta inicial del corpus,
            # sin duplicar documentos por otras validaciones.
            initial_label_exists = (
                select(Validation.id)
                .where(
                    Validation.document_id == Document.id,
                    Validation.validation_type == "initial_label",
                    Validation.validated_department
                    == filters.department,
                )
                .exists()
            )

            statement = statement.where(
                initial_label_exists
            )

        return statement

    def list_documents(
        self,
        *,
        filters: DocumentFilters | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> list[Document]:
        """Lista documentos de forma paginada."""

        if limit < 1 or limit > 100:
            raise ValueError(
                "limit debe estar entre 1 y 100"
            )

        if offset < 0:
            raise ValueError(
                "offset no puede ser negativo"
            )

        filters = filters or DocumentFilters()

        statement = (
            self._filtered_statement(filters)
            .order_by(
                Document.created_at.asc(),
                Document.id.asc(),
            )
            .limit(limit)
            .offset(offset)
        )

        return list(
            self.session.scalars(statement).all()
        )

    def count_documents(
        self,
        *,
        filters: DocumentFilters | None = None,
    ) -> int:
        """Cuenta registros aplicando los mismos filtros."""

        filters = filters or DocumentFilters()

        filtered = (
            self._filtered_statement(filters)
            .with_only_columns(Document.id)
            .order_by(None)
            .subquery()
        )

        statement = select(func.count()).select_from(
            filtered
        )

        return self.session.scalar(statement) or 0
