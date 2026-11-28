from datetime import datetime, timezone
from uuid import uuid4
from sqlalchemy import ForeignKeyConstraint

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


def new_uuid() -> str:
    """Genera un identificador único."""
    return str(uuid4())


def utc_now() -> datetime:
    """Devuelve la fecha y hora actual en UTC."""
    return datetime.now(timezone.utc)


class Department(Base):
    """
    Catálogo de los seis departamentos
    de Norte Lúdico Studios.
    """

    __tablename__ = "departments"

    code: Mapped[str] = mapped_column(
        String(30),
        primary_key=True,
    )

    name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )


class Document(Base):
    """
    Representa un documento registrado
    en el repositorio.
    """

    __tablename__ = "documents"

    __table_args__ = (
        CheckConstraint(
            "source IN ('initial_corpus', 'user_upload')",
            name="valid_source",
        ),
        CheckConstraint(
            "document_status IN "
            "('pending', 'validated', 'rejected', 'archived')",
            name="valid_status",
        ),
        CheckConstraint(
            "is_searchable IN (0, 1)",
            name="valid_searchable",
        ),
        UniqueConstraint(
            "source",
            "source_key",
            name="uq_documents_source_key",
        ),
    )

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=new_uuid,
    )

    original_filename: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    title: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    source: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    source_key: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    storage_path: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        unique=True,
    )

    sha256: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )

    document_status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="pending",
    )

    is_searchable: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    created_at: Mapped[datetime] = mapped_column(
        nullable=False,
        default=utc_now,
    )

    updated_at: Mapped[datetime] = mapped_column(
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
    )


class ModelVersion(Base):
    """
    Registra las versiones de los
    clasificadores entrenados.
    """

    __tablename__ = "model_versions"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=new_uuid,
    )

    model_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        unique=True,
    )

    algorithm: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    artifact_path: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    artifact_sha256: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
    )

    config_json: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    metrics_json: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    trained_at: Mapped[datetime | None] = mapped_column(
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        nullable=False,
        default=utc_now,
    )


class Classification(Base):
    """
    Almacena una predicción automática.

    La predicción no es una validación
    ni se considera una etiqueta definitiva.
    """

    __tablename__ = "classifications"
    __table_args__ = (
    UniqueConstraint(
        "id",
        "document_id",
        name="uq_classifications_id_document",
    ),
    )

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=new_uuid,
    )

    document_id: Mapped[str] = mapped_column(
        ForeignKey(
            "documents.id",
            ondelete="RESTRICT",
        ),
        nullable=False,
        index=True,
    )

    model_version_id: Mapped[str] = mapped_column(
        ForeignKey(
            "model_versions.id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )

    predicted_department: Mapped[str] = mapped_column(
        ForeignKey(
            "departments.code",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        nullable=False,
        default=utc_now,
    )


class Validation(Base):
    """
    Conserva las confirmaciones y correcciones
    humanas de las categorías documentales.

    Cada nueva validación crea un registro.
    """

    __tablename__ = "validations"

    __table_args__ = (
    CheckConstraint(
        "validation_type IN "
        "('confirmed', 'corrected', 'initial_label')",
        name="valid_validation_type",
    ),
    ForeignKeyConstraint(
        ["classification_id", "document_id"],
        [
            "classifications.id",
            "classifications.document_id",
        ],
        name="fk_validations_classification_document",
        ondelete="RESTRICT",
    ),
)

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=new_uuid,
    )

    document_id: Mapped[str] = mapped_column(
        ForeignKey("documents.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    classification_id: Mapped[str | None] = mapped_column(
    String(36),
    nullable=True,
    )   

    validated_department: Mapped[str] = mapped_column(
        ForeignKey("departments.code", ondelete="RESTRICT"),
        nullable=False,
    )

    validation_type: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    validator_id: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        nullable=False,
        default=utc_now,
    )


class SearchQuery(Base):
    """
    Registra una consulta ejecutada.

    La política de retención se definirá
    durante gobernanza de datos.
    """

    __tablename__ = "search_queries"

    __table_args__ = (
        CheckConstraint(
            "top_k >= 1",
            name="positive_top_k",
        ),
        CheckConstraint(
            "result_count >= 0",
            name="nonnegative_result_count",
        ),
    )

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=new_uuid,
    )

    query_text: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    top_k: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    result_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    index_version: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        nullable=False,
        default=utc_now,
    )


class SearchResult(Base):
    """
    Conserva la posición y similitud
    de un documento recuperado.
    """

    __tablename__ = "search_results"

    __table_args__ = (
        UniqueConstraint(
            "search_query_id",
            "rank_position",
            name="uq_search_results_query_rank",
        ),
        UniqueConstraint(
            "search_query_id",
            "document_id",
            name="uq_search_results_query_document",
        ),
        CheckConstraint(
            "rank_position >= 1",
            name="positive_rank",
        ),
        CheckConstraint(
            "similarity_score >= 0 "
            "AND similarity_score <= 1",
            name="valid_similarity",
        ),
    )

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=new_uuid,
    )

    search_query_id: Mapped[str] = mapped_column(
        ForeignKey("search_queries.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    document_id: Mapped[str] = mapped_column(
        ForeignKey("documents.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    rank_position: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    similarity_score: Mapped[float] = mapped_column(
        nullable=False,
    )


class AuditEvent(Base):
    """
    Registra eventos relevantes del sistema.

    No almacena contraseñas ni documentos
    completos dentro del historial.
    """

    __tablename__ = "audit_events"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=new_uuid,
    )

    actor_id: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    action: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    entity_type: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    entity_id: Mapped[str] = mapped_column(
        String(36),
        nullable=False,
    )

    details_json: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        nullable=False,
        default=utc_now,
    )

