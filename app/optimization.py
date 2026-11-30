"""
Herramientas para los experimentos de optimización del buscador (EVA-03).

Principios para que la comparación sea confiable:

- Métrica principal declarada de antemano: nDCG@5 (relevancia graduada).
- Regla de selección fija: entre las configuraciones a menos de
  ``TOLERANCE`` del mejor nDCG@5 se elige la más simple (menos cambios
  respecto a la línea base); el desempate es MRR.
- Cada mejora se compara con la línea base consulta por consulta
  (bootstrap pareado) para distinguir señal de ruido.
- La selección se valida con dos mitades del conjunto de consultas:
  se elige con una mitad y se mide en la otra.
"""

import itertools
from dataclasses import dataclass, fields, replace

import numpy as np

from app.evaluation import evaluate
from app.search import BASELINE_CONFIG, DocumentSearchIndex, SearchConfig

PRIMARY_METRIC = "ndcg@5"
SECONDARY_METRIC = "mrr"
KS = (1, 3, 5, 10)
TOLERANCE = 0.005


@dataclass
class ConfigResult:
    name: str
    config: SearchConfig
    evaluation: object

    def summary(self, category=None):
        return self.evaluation.summary(category)

    def per_query(self, metric=PRIMARY_METRIC):
        return {
            r.query_id: r.metrics[metric]
            for r in self.evaluation.per_query
        }

    def mean(self, metric=PRIMARY_METRIC, query_ids=None):
        values = self.per_query(metric)
        ids = values if query_ids is None else query_ids
        return float(np.mean([values[q] for q in ids]))


def run_config(documents, config, queries, relevance, name=None, ks=KS):
    index = DocumentSearchIndex(documents, config=config)
    evaluation = evaluate(index.search, queries, relevance, ks=ks)

    return ConfigResult(
        name=name or describe_config(config),
        config=config,
        evaluation=evaluation,
    )


# ---------------------------------------------------------------------------
# Espacio de búsqueda
# ---------------------------------------------------------------------------

def describe_config(config):
    """Descripción corta de lo que difiere de la línea base."""
    parts = []
    base = BASELINE_CONFIG

    if config.ranking == "bm25":
        parts.append(f"BM25(k1={config.bm25_k1}, b={config.bm25_b})")
    if config.ngram_range != base.ngram_range:
        parts.append(f"n-gramas {config.ngram_range}")
    if config.remove_stopwords:
        parts.append("stopwords")
    if config.stemming:
        parts.append("stemming")
    if config.sublinear_tf:
        parts.append("TF sublineal")
    if config.title_weight != base.title_weight:
        parts.append(f"título x{config.title_weight}")
    if config.max_df != base.max_df:
        parts.append(f"max_df {config.max_df}")
    if config.min_score:
        parts.append(f"score mínimo {config.min_score}")

    return " + ".join(parts) if parts else "línea base"


def complexity(config):
    """Número de parámetros que difieren de la línea base."""
    return sum(
        getattr(config, f.name) != getattr(BASELINE_CONFIG, f.name)
        for f in fields(SearchConfig)
    )


def one_factor_experiments():
    """Un cambio a la vez respecto a la línea base."""
    base = BASELINE_CONFIG

    return [
        ("N-gramas (1, 1)", replace(base, ngram_range=(1, 1))),
        ("N-gramas (1, 3)", replace(base, ngram_range=(1, 3))),
        ("Quitar stopwords", replace(base, remove_stopwords=True)),
        ("Stemming en español", replace(base, stemming=True)),
        ("TF sublineal", replace(base, sublinear_tf=True)),
        ("Título x2", replace(base, title_weight=2)),
        ("Título x3", replace(base, title_weight=3)),
        ("max_df 0.8", replace(base, max_df=0.8)),
        ("max_df 0.5", replace(base, max_df=0.5)),
        ("BM25 (k1=1.2, b=0.75)", replace(base, ranking="bm25")),
    ]


def config_grid():
    """Todas las combinaciones de TF-IDF y BM25 que se comparan."""
    configs = []

    for ngram, stop, stem, sub, title, max_df in itertools.product(
        [(1, 1), (1, 2)],
        [False, True],
        [False, True],
        [False, True],
        [1, 2],
        [1.0, 0.5],
    ):
        configs.append(SearchConfig(
            ngram_range=ngram,
            remove_stopwords=stop,
            stemming=stem,
            sublinear_tf=sub,
            title_weight=title,
            max_df=max_df,
        ))

    for ngram, stop, stem, k1, b in itertools.product(
        [(1, 1), (1, 2)],
        [False, True],
        [False, True],
        [0.9, 1.2, 1.5, 2.0],
        [0.4, 0.75, 1.0],
    ):
        configs.append(SearchConfig(
            ngram_range=ngram,
            remove_stopwords=stop,
            stemming=stem,
            ranking="bm25",
            bm25_k1=k1,
            bm25_b=b,
        ))

    return configs


# ---------------------------------------------------------------------------
# Selección
# ---------------------------------------------------------------------------

def select_config(results, query_ids=None, tolerance=TOLERANCE):
    """
    Elige la configuración más simple entre las que quedan a menos de
    ``tolerance`` del mejor nDCG@5. Desempata por MRR y por nombre.
    """
    if not results:
        raise ValueError("No hay resultados para elegir.")

    primary = {
        id(r): r.mean(PRIMARY_METRIC, query_ids) for r in results
    }
    best = max(primary.values())

    finalists = [
        r for r in results
        if best - primary[id(r)] <= tolerance
    ]

    return min(
        finalists,
        key=lambda r: (
            complexity(r.config),
            -r.mean(SECONDARY_METRIC, query_ids),
            r.name,
        ),
    )


def split_folds(queries, answerable_ids):
    """
    Divide las consultas con respuesta en dos mitades, alternando dentro
    de cada categoría para que ambas queden balanceadas.
    """
    folds = ([], [])
    by_category = {}

    for q in sorted(queries, key=lambda q: q.query_id):
        if q.query_id in answerable_ids:
            by_category.setdefault(q.category, []).append(q.query_id)

    for ids in by_category.values():
        for position, query_id in enumerate(ids):
            folds[position % 2].append(query_id)

    return folds


def cross_validate_selection(results, baseline, folds):
    """
    Elige con una mitad de las consultas y mide la mejora sobre la otra.
    Devuelve una fila por mitad con la configuración elegida y la
    diferencia de nDCG@5 contra la línea base en datos no vistos.
    """
    rows = []

    for held_out in (0, 1):
        test_ids = folds[held_out]
        train_ids = folds[1 - held_out]

        chosen = select_config(results, train_ids)
        delta = (
            chosen.mean(PRIMARY_METRIC, test_ids)
            - baseline.mean(PRIMARY_METRIC, test_ids)
        )

        rows.append({
            "fold": held_out + 1,
            "train_size": len(train_ids),
            "test_size": len(test_ids),
            "chosen": chosen,
            "train_ndcg": chosen.mean(PRIMARY_METRIC, train_ids),
            "test_ndcg": chosen.mean(PRIMARY_METRIC, test_ids),
            "baseline_test_ndcg": baseline.mean(PRIMARY_METRIC, test_ids),
            "test_delta": delta,
        })

    return rows


# ---------------------------------------------------------------------------
# Comparación estadística
# ---------------------------------------------------------------------------

def paired_deltas(candidate, baseline, metric=PRIMARY_METRIC):
    base = baseline.per_query(metric)
    cand = candidate.per_query(metric)

    return np.array([cand[q] - base[q] for q in sorted(base)])


def paired_bootstrap(deltas, resamples=5000, seed=0, confidence=0.95):
    """Media de las diferencias y su intervalo por bootstrap pareado."""
    deltas = np.asarray(deltas, dtype=float)

    if deltas.size == 0:
        raise ValueError("No hay diferencias que remuestrear.")

    rng = np.random.default_rng(seed)
    samples = rng.choice(
        deltas, size=(resamples, deltas.size), replace=True
    ).mean(axis=1)

    alpha = (1 - confidence) / 2

    return (
        float(deltas.mean()),
        float(np.quantile(samples, alpha)),
        float(np.quantile(samples, 1 - alpha)),
    )


def win_loss_tie(deltas, epsilon=1e-9):
    deltas = np.asarray(deltas)

    return (
        int((deltas > epsilon).sum()),
        int((deltas < -epsilon).sum()),
        int((np.abs(deltas) <= epsilon).sum()),
    )


# ---------------------------------------------------------------------------
# Umbral de score (consultas sin respuesta)
# ---------------------------------------------------------------------------

THRESHOLDS = {
    "tfidf": (0.0, 0.02, 0.04, 0.06, 0.08, 0.10, 0.12, 0.15, 0.20),
    "bm25": (0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 8.0, 10.0),
}


def top_scores(documents, config, queries, relevance):
    """Mejor score de cada consulta, separado por tipo de consulta."""
    index = DocumentSearchIndex(
        documents, config=replace(config, min_score=0.0)
    )
    answerable, no_answer = [], []

    for q in queries:
        results = index.search(q.query, 1)
        score = results[0]["score"] if results else 0.0

        (answerable if relevance.get(q.query_id) else no_answer).append(
            (q.query_id, score)
        )

    return answerable, no_answer


def threshold_analysis(documents, config, queries, relevance):
    """Efecto de cada umbral sobre calidad y falsos positivos."""
    rows = []

    for threshold in THRESHOLDS[config.ranking]:
        result = run_config(
            documents,
            replace(config, min_score=threshold),
            queries,
            relevance,
        )
        summary = result.summary()
        empty = sum(1 for r in result.evaluation.per_query if not r.ranking)

        rows.append({
            "threshold": threshold,
            "ndcg@5": summary["ndcg@5"],
            "recall@5": summary["recall@5"],
            "mrr": summary["mrr"],
            "false_positive_rate": result.evaluation.false_positive_rate(),
            "answerable_without_results": empty,
        })

    return rows


def select_threshold(rows, tolerance=TOLERANCE):
    """
    Un umbral solo se adopta si reduce los falsos positivos sin bajar
    el nDCG@5 más de ``tolerance``. Entre los que cumplen se elige el de
    menos falsos positivos (y, a igualdad, el más bajo). Si ninguno
    mejora, se devuelve la fila sin umbral.
    """
    reference = rows[0]
    valid = [
        r for r in rows[1:]
        if reference["ndcg@5"] - r["ndcg@5"] <= tolerance
        and r["false_positive_rate"] is not None
        and r["false_positive_rate"] < reference["false_positive_rate"]
    ]

    if not valid:
        return reference

    return min(
        valid,
        key=lambda r: (r["false_positive_rate"], r["threshold"]),
    )


# ---------------------------------------------------------------------------
# Ablación
# ---------------------------------------------------------------------------

def ablation(documents, config, queries, relevance, selected):
    """
    Quita de ``config`` un componente a la vez (lo regresa a su valor de
    la línea base) para medir cuánto aporta cada uno.
    """
    rows = []

    for f in fields(SearchConfig):
        if f.name == "min_score":
            continue

        if getattr(config, f.name) == getattr(BASELINE_CONFIG, f.name):
            continue

        reduced = replace(
            config, **{f.name: getattr(BASELINE_CONFIG, f.name)}
        )
        without = run_config(documents, reduced, queries, relevance)
        deltas = paired_deltas(selected, without)
        mean, low, high = paired_bootstrap(deltas)

        rows.append({
            "component": f.name,
            "without": without,
            "delta": mean,
            "ci_low": low,
            "ci_high": high,
            "wins_losses_ties": win_loss_tie(deltas),
        })

    return rows
