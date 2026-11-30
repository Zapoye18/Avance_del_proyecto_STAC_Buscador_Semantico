import math

import pytest

from app.evaluation import (
    EvalQuery,
    average_precision_at_k,
    evaluate,
    hit_rate_at_k,
    load_queries,
    load_relevance,
    ndcg_at_k,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
)


# Ranking de ejemplo: relevantes b (grado 2), e (1) y z (1, nunca recuperado)
RANKING = ["a", "b", "c", "d", "e"]
JUDGMENTS = {"b": 2, "e": 1, "z": 1}
RELEVANT = set(JUDGMENTS)


def test_precision_at_k():
    assert precision_at_k(RANKING, RELEVANT, 1) == 0
    assert precision_at_k(RANKING, RELEVANT, 3) == pytest.approx(1 / 3)
    assert precision_at_k(RANKING, RELEVANT, 5) == pytest.approx(2 / 5)


def test_precision_divides_by_k_when_ranking_is_short():
    assert precision_at_k(["b"], RELEVANT, 5) == pytest.approx(1 / 5)


def test_recall_at_k():
    assert recall_at_k(RANKING, RELEVANT, 3) == pytest.approx(1 / 3)
    assert recall_at_k(RANKING, RELEVANT, 5) == pytest.approx(2 / 3)


def test_hit_rate_at_k():
    assert hit_rate_at_k(RANKING, RELEVANT, 1) == 0.0
    assert hit_rate_at_k(RANKING, RELEVANT, 2) == 1.0


def test_reciprocal_rank():
    assert reciprocal_rank(RANKING, RELEVANT) == pytest.approx(1 / 2)
    assert reciprocal_rank(["x", "y"], RELEVANT) == 0.0
    assert reciprocal_rank([], RELEVANT) == 0.0


def test_average_precision_at_k():
    # aciertos en posiciones 2 y 5: (1/2 + 2/5) / min(3, 5)
    expected = (1 / 2 + 2 / 5) / 3
    assert average_precision_at_k(RANKING, RELEVANT, 5) == pytest.approx(
        expected
    )


def test_ndcg_at_k_uses_graded_gains():
    actual = 3 / math.log2(3) + 1 / math.log2(6)
    ideal = 3 / math.log2(2) + 1 / math.log2(3) + 1 / math.log2(4)

    assert ndcg_at_k(RANKING, JUDGMENTS, 5) == pytest.approx(actual / ideal)


def test_ndcg_is_one_for_ideal_ranking():
    ranking = ["b", "e", "z", "a"]

    assert ndcg_at_k(ranking, JUDGMENTS, 4) == pytest.approx(1.0)


def test_metrics_reject_invalid_k():
    for k in (0, -1, 1.5, True):
        with pytest.raises(ValueError):
            precision_at_k(RANKING, RELEVANT, k)


def test_metrics_reject_empty_relevant_set():
    with pytest.raises(ValueError):
        recall_at_k(RANKING, set(), 3)
    with pytest.raises(ValueError):
        average_precision_at_k(RANKING, set(), 3)
    with pytest.raises(ValueError):
        ndcg_at_k(RANKING, {}, 3)


# ---------------------------------------------------------------------------
# evaluate() con un buscador simulado
# ---------------------------------------------------------------------------

QUERIES = [
    EvalQuery("Q1", "uno", "lenguaje_natural"),
    EvalQuery("Q2", "dos", "palabra_clave"),
    EvalQuery("Q3", "fuera de dominio", "sin_respuesta"),
]

RELEVANCE = {
    "Q1": {"d1": 2, "d2": 1},
    "Q2": {"d9": 2},
}

FAKE_RANKINGS = {
    "uno": ["d1", "x", "d2"],
    "dos": ["x", "y", "z"],
    "fuera de dominio": ["x"],
}


def fake_search(query, top_k):
    return [
        {"document_id": doc}
        for doc in FAKE_RANKINGS[query][:top_k]
    ]


def test_evaluate_separates_answerable_and_no_answer_queries():
    result = evaluate(fake_search, QUERIES, RELEVANCE, ks=(1, 3))

    assert [r.query_id for r in result.per_query] == ["Q1", "Q2"]
    assert [r.query_id for r in result.no_answer] == ["Q3"]
    assert result.false_positive_rate() == 1.0


def test_evaluate_macro_averages():
    result = evaluate(fake_search, QUERIES, RELEVANCE, ks=(1, 3))
    summary = result.summary()

    # Q1: RR 1, Q2: RR 0
    assert summary["mrr"] == pytest.approx(0.5)
    assert summary["hit_rate@1"] == pytest.approx(0.5)
    # Q1 recall@3 = 2/2, Q2 = 0
    assert summary["recall@3"] == pytest.approx(0.5)


def test_evaluate_strict_threshold_ignores_grade_one():
    strict = evaluate(
        fake_search, QUERIES, RELEVANCE, ks=(3,), min_relevance=2
    )

    q1 = next(r for r in strict.per_query if r.query_id == "Q1")

    assert q1.num_relevant == 1
    assert q1.metrics["recall@3"] == 1.0


def test_evaluate_reports_failures_and_categories():
    result = evaluate(fake_search, QUERIES, RELEVANCE, ks=(3,))

    assert [r.query_id for r in result.failures()] == ["Q2"]
    assert result.categories() == ["lenguaje_natural", "palabra_clave"]
    assert result.summary("palabra_clave")["mrr"] == 0.0


def test_evaluate_rejects_judgments_for_unknown_queries():
    with pytest.raises(ValueError):
        evaluate(fake_search, QUERIES, {"Q99": {"d1": 2}})


def test_evaluate_rejects_duplicate_documents_in_ranking():
    def bad_search(query, top_k):
        return [{"document_id": "d1"}, {"document_id": "d1"}]

    with pytest.raises(ValueError):
        evaluate(bad_search, QUERIES[:1], RELEVANCE)


def test_evaluate_rejects_invalid_configuration():
    with pytest.raises(ValueError):
        evaluate(fake_search, QUERIES, RELEVANCE, ks=(0,))
    with pytest.raises(ValueError):
        evaluate(fake_search, QUERIES, RELEVANCE, min_relevance=3)


# ---------------------------------------------------------------------------
# Integración con el buscador real y el dataset EVA-01
# ---------------------------------------------------------------------------

def test_baseline_runs_on_real_index_and_dataset():
    from app.search import build_search_index

    index = build_search_index()
    result = evaluate(
        index.search,
        load_queries(),
        load_relevance(),
        ks=(1, 5),
    )

    summary = result.summary()

    assert result.per_query
    assert all(0 <= value <= 1 for value in summary.values())
    assert summary["recall@5"] >= summary["recall@1"]
    assert summary["hit_rate@5"] >= summary["hit_rate@1"]
