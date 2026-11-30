from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import scipy.sparse as sp

from sklearn.feature_extraction.text import (
    CountVectorizer,
    TfidfVectorizer,
)
from sklearn.metrics.pairwise import cosine_similarity

from app.analysis import SpanishAnalyzer
from app.extraction import extract_document
from app.preprocessing import prepare_for_search

import hashlib
import os
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.connection import SessionLocal
from app.database.models import Document, Classification


ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "data/corpus"


@dataclass
class SearchDocument:
    document_id: str
    filename: str
    department: str
    title: str
    text: str


@dataclass(frozen=True)
class SearchConfig:
    """
    Parámetros del índice. Los valores por defecto reproducen el
    buscador TF-IDF original (línea base de EVA-02).
    """

    ngram_range: tuple = (1, 2)
    remove_stopwords: bool = False
    stemming: bool = False
    sublinear_tf: bool = False
    title_weight: int = 1
    max_df: float = 1.0
    ranking: str = "tfidf"  # "tfidf" (coseno) o "bm25"
    bm25_k1: float = 1.2
    bm25_b: float = 0.75
    # Los resultados con score menor se descartan (escala propia de
    # cada función de ranking; para "tfidf" es similitud coseno).
    min_score: float = 0.0

    def __post_init__(self):
        low, high = self.ngram_range

        if not 1 <= low <= high:
            raise ValueError("ngram_range inválido.")

        if self.ranking not in ("tfidf", "bm25"):
            raise ValueError("ranking debe ser 'tfidf' o 'bm25'.")

        if (
            not isinstance(self.title_weight, int)
            or isinstance(self.title_weight, bool)
            or self.title_weight < 1
        ):
            raise ValueError("title_weight debe ser un entero >= 1.")

        if not 0 < self.max_df <= 1:
            raise ValueError("max_df debe estar en (0, 1].")

        if self.bm25_k1 <= 0 or not 0 <= self.bm25_b <= 1:
            raise ValueError("Parámetros BM25 inválidos.")

        if self.min_score < 0:
            raise ValueError("min_score no puede ser negativo.")

    def to_dict(self):
        data = asdict(self)
        data["ngram_range"] = list(self.ngram_range)
        return data


# Configuración original, usada como línea base en los experimentos.
BASELINE_CONFIG = SearchConfig()

# Configuración elegida en EVA-03 (ver docs/experiments.md y
# data/evaluation/reports/optimization_report.md).
SELECTED_CONFIG = SearchConfig(
    remove_stopwords=True,
    stemming=True,
    title_weight=2,
)


class DocumentSearchIndex:
    """
    Índice documental. Cada documento ocupa una fila de la matriz de
    pesos; la función de ranking (TF-IDF con coseno o BM25) y el análisis
    de texto se controlan con ``SearchConfig``.
    """

    def __init__(self, documents, config=None):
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
        self.config = config or SELECTED_CONFIG

        analyzer = SpanishAnalyzer(
            ngram_range=self.config.ngram_range,
            remove_stopwords=self.config.remove_stopwords,
            stemming=self.config.stemming,
        )

        # Repetir el título aumenta su peso dentro del documento.
        texts = [
            (f"{doc.title}\n" * (self.config.title_weight - 1)) + doc.text
            for doc in documents
        ]

        if self.config.ranking == "tfidf":
            self.vectorizer = TfidfVectorizer(
                analyzer=analyzer,
                sublinear_tf=self.config.sublinear_tf,
                max_df=self.config.max_df,
                norm="l2",
            )
            self.matrix = self.vectorizer.fit_transform(texts)
        else:
            self.vectorizer = CountVectorizer(
                analyzer=analyzer,
                max_df=self.config.max_df,
            )
            counts = self.vectorizer.fit_transform(texts)
            self.matrix = self._bm25_weights(counts)

    def _bm25_weights(self, counts):
        """Pesos BM25 de cada término en cada documento."""
        k1 = self.config.bm25_k1
        b = self.config.bm25_b

        counts = counts.tocoo().astype(float)
        n_docs = counts.shape[0]

        doc_freq = np.bincount(counts.col, minlength=counts.shape[1])
        idf = np.log(1 + (n_docs - doc_freq + 0.5) / (doc_freq + 0.5))

        doc_len = np.asarray(
            counts.tocsr().sum(axis=1)
        ).ravel()
        avg_len = doc_len.mean()

        denominator = counts.data + k1 * (
            1 - b + b * doc_len[counts.row] / avg_len
        )
        weights = idf[counts.col] * counts.data * (k1 + 1) / denominator

        return sp.csr_matrix(
            (weights, (counts.row, counts.col)),
            shape=counts.shape,
        )

    def _scores(self, query):
        query_vector = self.vectorizer.transform([query])

        if self.config.ranking == "tfidf":
            return cosine_similarity(query_vector, self.matrix)[0]

        presence = (query_vector > 0).astype(float)

        return np.asarray(
            (self.matrix @ presence.T).todense()
        ).ravel()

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

        similarities = self._scores(query)

        ranking = np.argsort(
            -similarities,
            kind="stable",
        )

        results = []

        for index in ranking:
            score = float(similarities[index])

            # No devolvemos documentos sin coincidencia con el
            # vocabulario ni por debajo del score mínimo.
            if score <= 0 or score < self.config.min_score:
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

    # 1. Corpus original.
    for path in sorted(corpus.rglob("*.txt")):
        extracted = extract_document(path)

        prepared_text = prepare_for_search(extracted)

        if not prepared_text.strip():
            continue

        documents.append(
            SearchDocument(
                document_id=path.stem,
                filename=path.name,
                department=path.parent.name,
                title=extracted.title or path.stem,
                text=prepared_text,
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
            "No se encontraron documentos para indexar"
        )

    # Reutilizamos el motor TF-IDF y coseno existente.
    return DocumentSearchIndex(documents, config=config)