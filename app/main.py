from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from fastapi import Depends
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.repositories.documents import DocumentRepository

from app.storage import list_documents, read_document
from app.preprocessing import normalize_text
from app.classification_api import router as classification_router

from app.search_api import (
    router as search_router,
)

from app.document_registry_api import (
    router as document_registry_router,
)


app = FastAPI(
    title="Norte Lúdico AI",
    version="0.1.0",
    description="Clasificación y búsqueda documental"
)


class TextRequest(BaseModel):
    text: str = Field(min_length=1)


# 2. Registrar el router de clasificación
app.include_router(classification_router)
# 3. Registrar el router de búsqueda
app.include_router(search_router)
# 4. Registrar el router de registro de documentos
app.include_router(document_registry_router)

@app.get("/health")
def health():
    return {"status": "ok"}


def get_documents(
    session: Session = Depends(get_db),
):
    repository = DocumentRepository(session)

    documents = repository.list_documents(
        limit=100,
        offset=0,
    )

    return {
        "documents": [
            document.original_filename
            for document in documents
        ]
    }


@app.get("/documents/{filename}")
def get_document(filename: str):
    try:
        text = read_document(filename)
    except FileNotFoundError:
        raise HTTPException(
            status_code=404,
            detail="Documento no encontrado"
        )
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail="Nombre de archivo inválido"
        )

    return {
        "filename": filename,
        "content": text
    }


@app.post("/preprocess")
def preprocess(request: TextRequest):
    cleaned = normalize_text(request.text)

    return {
        "original": request.text,
        "processed": cleaned
    }
