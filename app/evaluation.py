"""
Métricas de recuperación para evaluar el buscador.

El evaluador recibe cualquier función de búsqueda con la firma
``search(query, top_k) -> list[dict]`` (cada resultado con la clave
``document_id``). Así sirve igual para el buscador TF-IDF actual que
para futuros buscadores semánticos.

Definiciones (todas sobre las primeras k posiciones del ranking):

- Precision@k : relevantes recuperados / k.
- Recall@k    : relevantes recuperados / total de relevantes.
- HitRate@k   : 1 si hay al menos un relevante, 0 si no.
- RR          : 1 / posición del primer relevante (0 si no aparece).
                MRR es su promedio.
- AP@k        : promedio de la precisión en cada posición relevante,
                dividido entre min(total de relevantes, k).
- nDCG@k      : ganancia graduada 2^relevancia - 1 con descuento
                logarítmico, normalizada contra el ranking ideal.

Los promedios son macro: cada consulta pesa igual. Las consultas sin
documentos relevantes (``sin_respuesta``) no entran en esos promedios;
se reportan aparte porque miden falsos positivos.
"""

import csv
import math
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVALUATION_DIR = ROOT / "data/evaluation"
QUERIES_FILE = EVALUATION_DIR / "search_queries.csv"
RELEVANCE_FILE = EVALUATION_DIR / "search_relevance.csv"

DEFAULT_KS = (1, 3, 5, 10)


# ---------------------------------------------------------------------------
# Carga de datos
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class EvalQuery:
    query_id: str
    query: str
    category: str


def load_queries(path=QUERIES_FILE):
    with open(path, encoding="utf-8", newline="") as f:
        queries = [
            EvalQuery(
                query_id=row["query_id"],
                query=row["query"],
                category=row["category"],
            )
            for row in csv.DictReader(f)
        ]

    ids = [q.query_id for q in queries]
    if len(ids) != len(set(ids)):
        raise ValueError("Existen query_id duplicados.")

    return queries


def load_relevance(path=RELEVANCE_FILE):
    """Devuelve {query_id: {document_id: relevancia}}."""
    judgments = defaultdict(dict)

    with open(path, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            query_id = row["query_id"]
            document_id = row["document_id"]

            if document_id in judgments[query_id]:
                raise ValueError(
                    f"Juicio duplicado: {query_id} / {document_id}"
                )

            judgments[query_id][document_id] = int(row["relevance"])

    return dict(judgments)


# ---------------------------------------------------------------------------
# Métricas por consulta
# ---------------------------------------------------------------------------

def _relevant_set(judgments, min_relevance):
    return {
        doc
        for doc, grade in judgments.items()
        if grade >= min_relevance
    }


def precision_at_k(ranking, relevant, k):
    _check_k(k)
    hits = sum(1 for doc in ranking[:k] if doc in relevant)
    return hits / k


def recall_at_k(ranking, relevant, k):
    _check_k(k)
    if not relevant:
        raise ValueError("Recall no está definido sin relevantes.")
    hits = sum(1 for doc in ranking[:k] if doc in relevant)
    return hits / len(relevant)


def hit_rate_at_k(ranking, relevant, k):
    _check_k(k)
    return float(any(doc in relevant for doc in ranking[:k]))


def reciprocal_rank(ranking, relevant):
    for position, doc in enumerate(ranking, start=1):
        if doc in relevant:
            return 1 / position
    return 0.0


def average_precision_at_k(ranking, relevant, k):
    _check_k(k)
    if not relevant:
        raise ValueError("AP no está definido sin relevantes.")

    hits = 0
    total = 0.0

    for position, doc in enumerate(ranking[:k], start=1):
        if doc in relevant:
            hits += 1
            total += hits / position

    return total / min(len(relevant), k)


def ndcg_at_k(ranking, judgments, k):
    """nDCG con ganancia 2^relevancia - 1. ``judgments`` es {doc: grado}."""
    _check_k(k)

    def dcg(grades):
        return sum(
            (2 ** grade - 1) / math.log2(position + 1)
            for position, grade in enumerate(grades, start=1)
        )

    ideal = sorted(judgments.values(), reverse=True)[:k]
    ideal_dcg = dcg(ideal)

    if ideal_dcg == 0:
        raise ValueError("nDCG no está definido sin relevantes.")

    actual = [judgments.get(doc, 0) for doc in ranking[:k]]

    return dcg(actual) / ideal_dcg


def _check_k(k):
    if not isinstance(k, int) or isinstance(k, bool) or k < 1:
        raise ValueError("k debe ser un entero mayor que cero.")


# ---------------------------------------------------------------------------
# Evaluación completa
# ---------------------------------------------------------------------------

@dataclass
class QueryResult:
    query_id: str
    query: str
    category: str
    ranking: list
    num_relevant: int
    metrics: dict


@dataclass
class Evaluation:
    min_relevance: int
    ks: tuple
    per_query: list = field(default_factory=list)
    no_answer: list = field(default_factory=list)

    @property
    def answerable(self):
        return self.per_query

    def summary(self, category=None):
        """Promedio macro de cada métrica; ``None`` = todas las consultas."""
        rows = [
            r for r in self.per_query
            if category is None or r.category == category
        ]

        if not rows:
            return {}

        return {
            name: sum(r.metrics[name] for r in rows) / len(rows)
            for name in rows[0].metrics
        }

    def categories(self):
        return sorted({r.category for r in self.per_query})

    def failures(self, k=None):
        """Consultas con ningún relevante en las primeras k posiciones."""
        k = k or max(self.ks)
        return [
            r for r in self.per_query
            if r.metrics[f"hit_rate@{k}"] == 0
        ]

    def false_positive_rate(self):
        """Fracción de consultas sin respuesta que devolvieron resultados."""
        if not self.no_answer:
            return None
        returned = sum(1 for r in self.no_answer if r.ranking)
        return returned / len(self.no_answer)


def evaluate(
    search,
    queries,
    relevance,
    ks=DEFAULT_KS,
    min_relevance=1,
):
    """
    Ejecuta cada consulta y calcula las métricas.

    ``search(query, top_k)`` debe devolver una lista de diccionarios con
    ``document_id`` en orden de relevancia.
    ``min_relevance`` define qué grado cuenta como relevante en las
    métricas binarias (1 = permisivo, 2 = estricto). nDCG siempre usa
    los grados completos.
    """
    ks = tuple(sorted(set(ks)))
    for k in ks:
        _check_k(k)

    if min_relevance not in (1, 2):
        raise ValueError("min_relevance debe ser 1 o 2.")

    known = {q.query_id for q in queries}
    unknown = set(relevance) - known
    if unknown:
        raise ValueError(
            f"Juicios para consultas inexistentes: {sorted(unknown)}"
        )

    max_k = max(ks)
    evaluation = Evaluation(min_relevance=min_relevance, ks=ks)

    for q in queries:
        results = search(q.query, max_k)
        ranking = [r["document_id"] for r in results]

        if len(ranking) != len(set(ranking)):
            raise ValueError(
                f"El ranking de {q.query_id} repite documentos."
            )

        judgments = relevance.get(q.query_id, {})
        relevant = _relevant_set(judgments, min_relevance)

        if not relevant:
            evaluation.no_answer.append(
                QueryResult(
                    q.query_id, q.query, q.category,
                    ranking, 0, {},
                )
            )
            continue

        metrics = {"mrr": reciprocal_rank(ranking, relevant)}

        for k in ks:
            metrics[f"precision@{k}"] = precision_at_k(ranking, relevant, k)
            metrics[f"recall@{k}"] = recall_at_k(ranking, relevant, k)
            metrics[f"hit_rate@{k}"] = hit_rate_at_k(ranking, relevant, k)
            metrics[f"map@{k}"] = average_precision_at_k(
                ranking, relevant, k
            )
            metrics[f"ndcg@{k}"] = ndcg_at_k(ranking, judgments, k)

        evaluation.per_query.append(
            QueryResult(
                q.query_id, q.query, q.category,
                ranking, len(relevant), metrics,
            )
        )

    return evaluation
