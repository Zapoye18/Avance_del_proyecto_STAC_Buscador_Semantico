from dataclasses import dataclass, replace

import numpy as np
import pytest

from app.evaluation import EvalQuery
from app.optimization import (
    complexity,
    config_grid,
    describe_config,
    one_factor_experiments,
    paired_bootstrap,
    select_config,
    select_threshold,
    split_folds,
    win_loss_tie,
)
from app.search import BASELINE_CONFIG, SearchConfig


@dataclass
class FakeResult:
    name: str
    config: SearchConfig
    ndcg: float
    mrr: float = 0.5

    def mean(self, metric="ndcg@5", query_ids=None):
        return self.ndcg if metric == "ndcg@5" else self.mrr


def test_complexity_counts_changes_from_baseline():
    assert complexity(BASELINE_CONFIG) == 0
    assert complexity(replace(BASELINE_CONFIG, remove_stopwords=True)) == 1
    assert complexity(SearchConfig(
        remove_stopwords=True, stemming=True, title_weight=2
    )) == 3


def test_describe_config():
    assert describe_config(BASELINE_CONFIG) == "línea base"
    assert describe_config(
        SearchConfig(remove_stopwords=True, stemming=True)
    ) == "stopwords + stemming"


def test_grid_contains_baseline_and_has_no_duplicates():
    grid = config_grid()

    assert BASELINE_CONFIG in grid
    assert len(grid) == len(set(grid))
    assert {c.ranking for c in grid} == {"tfidf", "bm25"}


def test_one_factor_experiments_change_exactly_one_thing():
    for _, config in one_factor_experiments():
        assert complexity(config) == 1


def test_select_config_prefers_simpler_within_tolerance():
    simple = FakeResult("simple", SearchConfig(remove_stopwords=True), 0.880)
    complex_ = FakeResult(
        "complejo",
        SearchConfig(remove_stopwords=True, stemming=True, title_weight=2),
        0.884,
    )

    assert select_config([complex_, simple], tolerance=0.005) is simple


def test_select_config_takes_clear_winner():
    simple = FakeResult("simple", SearchConfig(remove_stopwords=True), 0.80)
    complex_ = FakeResult(
        "complejo", SearchConfig(remove_stopwords=True, stemming=True), 0.90
    )

    assert select_config([simple, complex_], tolerance=0.005) is complex_


def test_select_config_breaks_ties_with_mrr():
    a = FakeResult("a", SearchConfig(remove_stopwords=True), 0.9, mrr=0.8)
    b = FakeResult("b", SearchConfig(stemming=True), 0.9, mrr=0.9)

    assert select_config([a, b]) is b


def test_select_config_rejects_empty_input():
    with pytest.raises(ValueError):
        select_config([])


def test_paired_bootstrap_is_deterministic_and_brackets_the_mean():
    deltas = np.array([0.1, 0.2, 0.0, 0.3, -0.1, 0.2])

    first = paired_bootstrap(deltas, seed=1)
    second = paired_bootstrap(deltas, seed=1)
    mean, low, high = first

    assert first == second
    assert mean == pytest.approx(deltas.mean())
    assert low <= mean <= high


def test_paired_bootstrap_of_constant_gain_excludes_zero():
    _, low, high = paired_bootstrap(np.full(20, 0.05))

    assert low > 0 and high > 0


def test_paired_bootstrap_rejects_empty_input():
    with pytest.raises(ValueError):
        paired_bootstrap([])


def test_win_loss_tie():
    assert win_loss_tie([0.2, -0.1, 0.0, 0.3, 0.0]) == (2, 1, 2)


def test_split_folds_is_balanced_by_category():
    queries = [
        EvalQuery(f"Q{i:02d}", "q", "a" if i < 6 else "b")
        for i in range(12)
    ]
    folds = split_folds(queries, {q.query_id for q in queries})

    assert sorted(folds[0] + folds[1]) == sorted(q.query_id for q in queries)
    assert len(folds[0]) == len(folds[1]) == 6
    assert sum(1 for q in folds[0] if int(q[1:]) < 6) == 3


def test_split_folds_ignores_unanswerable_queries():
    queries = [EvalQuery("Q1", "q", "a"), EvalQuery("Q2", "q", "a")]

    folds = split_folds(queries, {"Q1"})

    assert folds[0] + folds[1] == ["Q1"]


def row(threshold, ndcg, fp):
    return {
        "threshold": threshold,
        "ndcg@5": ndcg,
        "false_positive_rate": fp,
    }


def test_select_threshold_requires_real_false_positive_reduction():
    rows = [row(0.0, 0.90, 1.0), row(0.02, 0.90, 1.0), row(0.04, 0.89, 1.0)]

    assert select_threshold(rows)["threshold"] == 0.0


def test_select_threshold_rejects_thresholds_that_hurt_quality():
    rows = [row(0.0, 0.90, 1.0), row(0.1, 0.70, 0.2)]

    assert select_threshold(rows)["threshold"] == 0.0


def test_select_threshold_adopts_a_harmless_improvement():
    rows = [
        row(0.0, 0.90, 1.0),
        row(0.05, 0.899, 0.5),
        row(0.08, 0.898, 0.5),
    ]

    assert select_threshold(rows)["threshold"] == 0.05
