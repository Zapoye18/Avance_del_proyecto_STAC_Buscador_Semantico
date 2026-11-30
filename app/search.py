from dataclasses import dataclass
from pathlib import Path

import numpy as np

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from app.analysis import SpanishAnalyzer
from app.extraction import extract_document
from app.preprocessing import prepare_for_search


ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "data/corpus"


@dataclass
class SearchDocument:
    document_id: str
    filename: str
    department: str
    title: str
    text: str


class DocumentSearchIndex:
    """
    Índice documental basado en TF-IDF.

    Cada documento ocupa una fila
    en la matriz de características.
    """

    def __init__(self, documents):
        if not documents:
            raise ValueError(
                "No hay documentos para indexar."
            )

        identifiers = [
            doc.document_id
            for doc in documents
        ]

        if len(identifiers) != len(set(identifiers)):
            raise ValueError(
                "Existen identificadores duplicados."
            )

        self.documents = documents

        self.vectorizer = TfidfVectorizer(
            lowercase=True,
            strip_accents="unicode",
            ngram_range=(1, 2),
            norm="l2",
        )

        texts = [
            doc.text
            for doc in documents
        ]

        self.matrix = self.vectorizer.fit_transform(
            texts
        )

    def search(self, query: str, top_k: int = 5):
        """
        Devuelve los documentos más relevantes
        ordenados por similitud coseno.
        """

        if not isinstance(query, str):
            raise TypeError(
                "La consulta debe ser texto."
            )

        if not query.strip():
            raise ValueError(
                "La consulta no puede estar vacía."
            )

        if not isinstance(top_k, int) or isinstance(top_k, bool):
            raise ValueError(
                "top_k debe ser un número entero."
            )

        if top_k < 1:
            raise ValueError(
                "top_k debe ser mayor que cero."
            )

        query_vector = self.vectorizer.transform(
            [query]
        )

        similarities = cosine_similarity(
            query_vector,
            self.matrix,
        )[0]

        ranking = np.argsort(
            -similarities,
            kind="stable",
        )

        results = []

        for index in ranking:
            score = float(similarities[index])

            # No devolvemos documentos sin
            # coincidencia con el vocabulario.
            if score <= 0:
                continue

            document = self.documents[index]

            results.append({
                "document_id": document.document_id,
                "filename": document.filename,
                "department": document.department,
                "title": document.title,
                "score": round(score, 4),
            })

            if len(results) >= top_k:
                break

        return results


def _skip(skipped, reason, document_id):
    """Anota por qué un documento registrado quedó fuera del índice."""
    if skipped is not None:
        skipped.setdefault(reason, []).append(document_id)


def load_registered_uploads(
    session: Session,
) -> list[SearchDocument]:
    """
    Incorpora documentos cargados por usuarios que
    tienen una clasificación guardada y están habilitados
    para búsqueda.

    No modifica SQLite.
    """

    documents_dir = Path(
        os.getenv(
            "DOCUMENTS_DIR",
            str(ROOT / "data" / "documents"),
        )
    ).resolve()

    statement = (
        select(Document)
        .where(
            Document.source == "user_upload",
            Document.is_searchable == 1,
            Document.document_status != "archived",
        )
        .order_by(Document.id)
    )

    registered = session.scalars(statement).all()
    results = []

    for document in registered:
        # Los nombres físicos de los documentos cargados
        # se generan a partir de su UUID.
        try:
            safe_id = str(UUID(document.id))
        except (ValueError, AttributeError):
            continue

        path = documents_dir / f"{safe_id}.txt"

        if not path.is_file():
            continue

        raw_content = path.read_bytes()

        if hashlib.sha256(raw_content).hexdigest() != document.sha256:
            continue

        classification = session.scalar(
            select(Classification)
            .where(
                Classification.document_id == document.id
            )
            .order_by(
                Classification.created_at.desc(),
                Classification.id.desc(),
            )
            .limit(1)
        )

        if classification is None:
            continue

        try:
            extracted = extract_document(path)
            prepared_text = prepare_for_search(extracted)
        except (UnicodeError, ValueError):
            continue

        if not prepared_text.strip():
            continue

        results.append(
            SearchDocument(
                document_id=document.id,
                filename=document.original_filename,
                department=classification.predicted_department,
                title=extracted.title or document.title,
                text=prepared_text,
            )
        )

    return results


def build_search_index(
    corpus=CORPUS,
    *,
    include_registered: bool = False,
    config=None,
):
    """
    Construye el índice TF-IDF.

    Por defecto conserva el comportamiento anterior
    para mantener la compatibilidad con las pruebas.

    La API puede incluir documentos registrados
    utilizando include_registered=True.
    """

    corpus = Path(corpus)

    documents = []

    for path in sorted(corpus.rglob("*.txt")):
        extracted = extract_document(path)

        text = prepare_for_search(
            extracted
        )

        if not text.strip():
            continue

        documents.append(
            SearchDocument(
                document_id=path.stem,
                filename=path.name,
                department=path.parent.name,
                title=extracted.title or path.stem,
                text=text,
            )
        )

    # 2. Documentos nuevos registrados en SQLite.
    if include_registered:
        with SessionLocal() as session:
            documents.extend(
                load_registered_uploads(session)
            )

    if not documents:
        raise ValueError(
            f"No se encontraron documentos en {corpus}"
        )

    # Reutilizamos el motor TF-IDF y coseno existente.
    return DocumentSearchIndex(documents, config=config)