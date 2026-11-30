"""
API de consulta de documentos registrados.
No modifica los endpoints documentales existentes.
"""
from app.search_api import get_search_index
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.repositories.documents import (
    DocumentFilters,
    DocumentRepository,
)

import hashlib
import os
from pathlib import Path
from uuid import uuid4

from fastapi import File, UploadFile

from app.database.models import Document
from app.classification import classify_document

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app import classification as classification_module
from app.database.models import Classification, ModelVersion
from app.audit import record_event


router = APIRouter(
    prefix="/registry",
    tags=["document-registry"],
)

class SavedClassificationResponse(BaseModel):
    classification_id: str
    document_id: str
    predicted_department: str
    model: str
    created_at: datetime
    persisted: bool = True


class DocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    original_filename: str
    title: str
    source: str
    source_key: str | None
    storage_path: str
    sha256: str
    document_status: str
    is_searchable: int

    department: str | None = None


class DocumentListResponse(BaseModel):
    total: int
    limit: int
    offset: int
    documents: list[DocumentResponse]

class RegisteredClassificationResponse(BaseModel):
    document_id: str
    original_filename: str
    predicted_department: str
    model: str
    persisted: bool = False



def serialize_document(document, repository):
    """
    Convierte el modelo ORM en una respuesta HTTP.
    """

    label = repository.get_initial_label(document.id)

    return DocumentResponse(
        id=document.id,
        original_filename=document.original_filename,
        title=document.title,
        source=document.source,
        source_key=document.source_key,
        storage_path=document.storage_path,
        sha256=document.sha256,
        document_status=document.document_status,
        is_searchable=document.is_searchable,
        department=(
            label.validated_department
            if label is not None
            else None
        ),
    )


@router.get(
    "/documents",
    response_model=DocumentListResponse,
)
def list_registered_documents(
    source: str | None = Query(default=None),
    status: str | None = Query(default=None),
    department: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_db),
):
    """
    Lista registros persistentes con filtros
    y paginacion.
    """

    repository = DocumentRepository(session)

    filters = DocumentFilters(
        source=source,
        status=status,
        department=department,
    )

    documents = repository.list_documents(
        filters=filters,
        limit=limit,
        offset=offset,
    )

    total = repository.count_documents(
        filters=filters
    )

    return DocumentListResponse(
        total=total,
        limit=limit,
        offset=offset,
        documents=[
            serialize_document(document, repository)
            for document in documents
        ],
    )


@router.get(
    "/documents/{document_id}",
    response_model=DocumentResponse,
)
def get_registered_document(
    document_id: str,
    session: Session = Depends(get_db),
):
    """
    Consulta un documento por su UUID persistente.
    """

    repository = DocumentRepository(session)

    document = repository.get_by_id(document_id)

    if document is None:
        raise HTTPException(
            status_code=404,
            detail="Documento registrado no encontrado",
        )

    return serialize_document(
        document,
        repository,
    )

# DAT-03.4A - CARGA PERSISTENTE DE DOCUMENTOS TXT
MAX_UPLOAD_SIZE = 2 * 1024 * 1024  # 2 MB

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def get_documents_directory() -> Path:
    """
    Directorio físico de los documentos cargados.
    Compatible con DOCUMENTS_DIR de Docker Compose.
    """
    configured = os.getenv("DOCUMENTS_DIR")

    if configured:
        return Path(configured).resolve()

    return (PROJECT_ROOT / "data" / "documents").resolve()


@router.post(
    "/documents",
    response_model=DocumentResponse,
    status_code=201,
)
def upload_registered_document(
    file: UploadFile = File(...),
    session: Session = Depends(get_db),
):
    """
    Valida un TXT, lo guarda físicamente
    y registra sus metadatos en SQLite.

    No clasifica ni indexa automáticamente.
    """

    filename = file.filename or ""

    # Evitar nombres con rutas.
    if (
        not filename
        or "/" in filename
        or "\\" in filename
        or "\x00" in filename
        or len(filename) > 255
    ):
        raise HTTPException(
            status_code=400,
            detail="Nombre de archivo inválido",
        )

    if Path(filename).suffix.lower() != ".txt":
        raise HTTPException(
            status_code=415,
            detail="Solo se permiten archivos TXT",
        )

    try:
        contents = file.file.read(MAX_UPLOAD_SIZE + 1)
    finally:
        file.file.close()

    if not contents:
        raise HTTPException(
            status_code=400,
            detail="El archivo está vacío",
        )

    if len(contents) > MAX_UPLOAD_SIZE:
        raise HTTPException(
            status_code=413,
            detail="El archivo supera los 2 MB",
        )

    try:
        contents.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(
            status_code=422,
            detail="El archivo debe contener texto UTF-8",
        )

    document_id = str(uuid4())
    stored_filename = f"{document_id}.txt"

    directory = get_documents_directory()
    directory.mkdir(parents=True, exist_ok=True)

    physical_path = directory / stored_filename

    document = Document(
        id=document_id,
        original_filename=filename,
        title=Path(filename).stem,
        source="user_upload",
        source_key=document_id,
        storage_path=f"data/documents/{stored_filename}",
        sha256=hashlib.sha256(contents).hexdigest(),
        document_status="pending",
        is_searchable=0,
    )

    try:
        # 'xb' impide sobrescribir un archivo existente.
        with physical_path.open("xb") as output:
            output.write(contents)

        session.add(document)

        # Auditoría: se guarda en la misma transacción que el alta.
        record_event(
            session,
            "document.uploaded",
            "document",
            document.id,
            details={
                "sha256": document.sha256,
                "size_bytes": len(contents),
                "source": document.source,
            },
        )

        session.commit()
        session.refresh(document)

    except Exception:
        session.rollback()
        physical_path.unlink(missing_ok=True)
        raise

    repository = DocumentRepository(session)

    return serialize_document(document, repository)

# DAT-03.4B - CLASIFICACION DE DOCUMENTOS REGISTRADOS
@router.post(
    "/documents/{document_id}/classify",
    response_model=RegisteredClassificationResponse,
)
def classify_registered_document(
    document_id: str,
    session: Session = Depends(get_db),
):
    """
    Clasifica un TXT previamente registrado por su UUID.

    Reutiliza el clasificador SVM existente.
    No guarda predicciones; solo registra en auditoría un fallo
    de integridad del archivo.
    """

    repository = DocumentRepository(session)

    document = repository.get_by_id(document_id)

    if document is None:
        raise HTTPException(
            status_code=404,
            detail="Documento registrado no encontrado",
        )

    if document.source != "user_upload":
        raise HTTPException(
            status_code=409,
            detail="Esta operación solo admite documentos cargados",
        )

    if document.document_status == "archived":
        raise HTTPException(
            status_code=409,
            detail="No se permite clasificar un documento archivado",
        )

    # Construimos la ruta desde un UUID validado,
    # no desde una ruta proporcionada por el cliente.
    from uuid import UUID

    try:
        safe_id = str(UUID(document.id))
    except (ValueError, AttributeError):
        raise HTTPException(
            status_code=409,
            detail="El registro contiene un identificador inválido",
        )

    physical_path = (
        get_documents_directory() / f"{safe_id}.txt"
    )

    if not physical_path.is_file():
        raise HTTPException(
            status_code=409,
            detail="El archivo físico del documento no existe",
        )

    # Verificar que el contenido no haya cambiado.
    current_sha256 = hashlib.sha256(
        physical_path.read_bytes()
    ).hexdigest()

    if current_sha256 != document.sha256:
        record_event(
            session,
            "integrity.failed",
            "document",
            document.id,
            details={
                "check": "document_sha256",
                "operation": "classify",
            },
        )
        session.commit()

        raise HTTPException(
            status_code=409,
            detail="El contenido del documento no coincide con su registro",
        )

    try:
        # Reutilizamos extracción, preprocesamiento
        # y predicción SVM existentes.
        result = classify_document(physical_path)

    except FileNotFoundError:
        raise HTTPException(
            status_code=503,
            detail="No está disponible el modelo de clasificación",
        )

    except (ValueError, UnicodeError) as error:
        raise HTTPException(
            status_code=422,
            detail=str(error),
        )
    
    return RegisteredClassificationResponse(
        document_id=document.id,
        original_filename=document.original_filename,
        predicted_department=result["predicted_department"],
        model=result["model"],
        persisted=False,
    )

# DAT-03.4C - PERSISTENCIA DE CLASIFICACIONES
def serialize_classification(classification, model_name):
    return SavedClassificationResponse(
        classification_id=classification.id,
        document_id=classification.document_id,
        predicted_department=classification.predicted_department,
        model=model_name,
        created_at=classification.created_at,
        persisted=True,
    )


@router.post(
    "/documents/{document_id}/classifications",
    response_model=SavedClassificationResponse,
    status_code=201,
)
def classify_and_save_document(
    document_id: str,
    session: Session = Depends(get_db),
):
    """
    Clasifica un documento registrado y guarda
    su prediccion en SQLite.

    No modifica las etiquetas humanas.
    """

    # Reutilizar toda la validacion y clasificacion
    # implementada en DAT-03.4B.
    prediction = classify_registered_document(
        document_id=document_id,
        session=session,
    )

    model_name = prediction.model

    # Confirmar la identidad del artefacto utilizado.
    if model_name != "svm_v1":
        raise HTTPException(
            status_code=409,
            detail="Version de modelo no reconocida",
        )

    artifact_path = classification_module.MODEL_PATH

    if not artifact_path.is_file():
        raise HTTPException(
            status_code=503,
            detail="No se encontro el artefacto del modelo",
        )

    artifact_hash = hashlib.sha256(
        artifact_path.read_bytes()
    ).hexdigest()

    try:
        model_version = session.scalar(
            select(ModelVersion).where(
                ModelVersion.model_name == model_name
            )
        )

        if model_version is None:
            model_version = ModelVersion(
                model_name=model_name,
                algorithm="LinearSVC",
                artifact_path=(
                    "models/classifier/svm_v1.joblib"
                ),
                artifact_sha256=artifact_hash,
                config_json="{}",
            )
            session.add(model_version)
            session.flush()

            record_event(
                session,
                "model.registered",
                "model_version",
                model_version.id,
                details={
                    "model": model_name,
                    "algorithm": model_version.algorithm,
                    "artifact_sha256": artifact_hash,
                },
            )

        elif model_version.artifact_sha256 != artifact_hash:
            session.rollback()
            record_event(
                session,
                "integrity.failed",
                "model_version",
                model_version.id,
                details={
                    "check": "model_artifact_sha256",
                    "model": model_name,
                },
            )
            session.commit()

            raise HTTPException(
                status_code=409,
                detail=(
                    "El artefacto SVM actual no coincide "
                    "con la version registrada"
                ),
            )

        classification = Classification(
            document_id=document_id,
            model_version_id=model_version.id,
            predicted_department=(
                prediction.predicted_department
            ),
        )
        
        session.add(classification)
        session.flush()

        record_event(
            session,
            "classification.saved",
            "classification",
            classification.id,
            details={
                "document_id": document_id,
                "model": model_name,
                "predicted_department": (
                    prediction.predicted_department
                ),
            },
        )

        # El documento ya dispone de una clasificación guardada.
        # Todavía no equivale a una validación humana.
        document = session.get(Document, document_id)
        was_searchable = document.is_searchable == 1
        document.is_searchable = 1

        if not was_searchable:
            record_event(
                session,
                "document.published",
                "document",
                document.id,
                details={
                    "reason": "transitional_exception",
                    "document_status": document.document_status,
                },
            )

        session.commit()
        session.refresh(classification)

    except HTTPException:
        session.rollback()
        raise

    except IntegrityError:
        session.rollback()
        raise HTTPException(
            status_code=409,
            detail=(
                "No fue posible registrar la prediccion "
                "por una restriccion de integridad"
            ),
        )
    get_search_index.cache_clear()
    return serialize_classification(
        classification,
        model_name,
    )


@router.get(
    "/documents/{document_id}/classifications",
    response_model=list[SavedClassificationResponse],
)
def list_saved_classifications(
    document_id: str,
    session: Session = Depends(get_db),
):
    """
    Consulta las predicciones persistidas
    de un documento, de la mas reciente
    a la mas antigua.
    """

    repository = DocumentRepository(session)

    document = repository.get_by_id(document_id)

    if document is None:
        raise HTTPException(
            status_code=404,
            detail="Documento registrado no encontrado",
        )

    statement = (
        select(Classification, ModelVersion.model_name)
        .join(
            ModelVersion,
            Classification.model_version_id
            == ModelVersion.id,
        )
        .where(
            Classification.document_id == document_id
        )
        .order_by(
            Classification.created_at.desc(),
            Classification.id.desc(),
        )
    )

    rows = session.execute(statement).all()

    return [
        serialize_classification(classification, model_name)
        for classification, model_name in rows
    ]
