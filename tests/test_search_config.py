import json
from pathlib import Path

import pytest

from app.evaluation import evaluate, load_queries, load_relevance
from app.search import (
    BASELINE_CONFIG,
    SELECTED_CONFIG,
    DocumentSearchIndex,
    SearchConfig,
    SearchDocument,
    build_search_index,
)

ROOT = Path(__file__).resolve().parents[1]
SELECTED_JSON = ROOT / "data/evaluation/reports/selected_search_config.json"


def make_documents():
    def doc(identifier, title, text):
        return SearchDocument(
            document_id=identifier,
            filename=f"{identifier}.txt",
            department="ingenieria",
            title=title,
            text=f"{title}\n{text}",
        )

    return [
        doc("A", "Autenticación de jugadores",
            "El servicio emite tokens con expiración de una hora."),
        doc("B", "Informe de rendimiento",
            "El servidor de jugadores tiene latencia alta en la arena."),
        doc("C", "Plan de marketing",
            "Campaña de redes sociales para la actualización."),
    ]


def test_default_config_is_the_original_baseline():
    assert BASELINE_CONFIG == SearchConfig()
    assert BASELINE_CONFIG.ngram_range == (1, 2)
    assert not BASELINE_CONFIG.remove_stopwords
    assert not BASELINE_CONFIG.stemming
    assert BASELINE_CONFIG.ranking == "tfidf"


@pytest.mark.parametrize("kwargs", [
    {"ngram_range": (2, 1)},
    {"ranking": "otro"},
    {"title_weight": 0},
    {"title_weight": 1.5},
    {"max_df": 0},
    {"max_df": 1.5},
    {"bm25_k1": 0},
    {"bm25_b": 1.5},
    {"min_score": -0.1},
])
def test_invalid_configs_are_rejected(kwargs):
    with pytest.raises(ValueError):
        SearchConfig(**kwargs)


def test_stemming_matches_word_variants():
    docs = make_documents()
    plain = DocumentSearchIndex(docs, SearchConfig(ngram_range=(1, 1)))
    stemmed = DocumentSearchIndex(
        docs, SearchConfig(ngram_range=(1, 1), stemming=True)
    )

    # "jugador" no comparte token con "jugadores" sin stemming
    assert plain.search("jugador") == []
    assert {r["document_id"] for r in stemmed.search("jugador")} == {"A", "B"}


def test_stopword_only_query_returns_nothing():
    index = DocumentSearchIndex(
        make_documents(), SearchConfig(remove_stopwords=True)
    )

    assert index.search("de la el en") == []


def test_bm25_ranks_relevant_document_first():
    index = DocumentSearchIndex(
        make_documents(),
        SearchConfig(ranking="bm25", ngram_range=(1, 1)),
    )

    results = index.search("latencia servidor", top_k=3)

    assert results[0]["document_id"] == "B"
    assert results[0]["score"] > 0
    assert [r["document_id"] for r in results] == ["B"]


def test_title_weight_boosts_title_matches():
    docs = [
        SearchDocument("T", "T.txt", "x", "latencia",
                       "latencia\nnota breve sobre servidores"),
        SearchDocument("B", "B.txt", "x", "otro",
                       "otro\nla latencia aparece una vez entre mucho "
                       "texto de relleno sobre servidores"),
    ]
    query = "latencia"

    weighted = DocumentSearchIndex(
        docs, SearchConfig(ngram_range=(1, 1), title_weight=3)
    )

    assert weighted.search(query)[0]["document_id"] == "T"


def test_min_score_filters_weak_results():
    docs = make_documents()
    open_index = DocumentSearchIndex(docs, SearchConfig(ngram_range=(1, 1)))
    strict_index = DocumentSearchIndex(
        docs, SearchConfig(ngram_range=(1, 1), min_score=0.9)
    )

    assert open_index.search("jugadores servidor")
    assert strict_index.search("jugadores servidor") == []


def test_selected_config_is_valid_and_default_for_the_index():
    index = DocumentSearchIndex(make_documents())

    assert index.config == SELECTED_CONFIG
    assert build_search_index().config == SELECTED_CONFIG


def test_selected_config_improves_on_baseline():
    queries, relevance = load_queries(), load_relevance()

    def ndcg5(config):
        index = build_search_index(config=config)
        return evaluate(
            index.search, queries, relevance, ks=(5,)
        ).summary()["ndcg@5"]

    assert ndcg5(SELECTED_CONFIG) > ndcg5(BASELINE_CONFIG)


def test_selected_config_matches_published_report():
    payload = json.loads(SELECTED_JSON.read_text(encoding="utf-8"))

    assert payload["config"] == SELECTED_CONFIG.to_dict()
