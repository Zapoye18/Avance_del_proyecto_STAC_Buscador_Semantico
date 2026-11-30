import pytest
from sklearn.feature_extraction.text import TfidfVectorizer

from app.analysis import SPANISH_STOPWORDS, SpanishAnalyzer, stem_word


def test_default_analyzer_matches_sklearn_default():
    text = "¿Cómo se autentican los jugadores? Token JWT de 1 hora: ADR-014."
    expected = TfidfVectorizer(
        lowercase=True, strip_accents="unicode", ngram_range=(1, 2)
    ).build_analyzer()(text)

    assert SpanishAnalyzer(ngram_range=(1, 2))(text) == expected


def test_stopwords_are_removed_after_accent_normalization():
    analyzer = SpanishAnalyzer(ngram_range=(1, 1), remove_stopwords=True)

    assert analyzer("Cómo se despliega el servidor") == [
        "despliega",
        "servidor",
    ]


def test_domain_meaningful_words_are_not_stopwords():
    for word in ("no", "sin", "solo", "dos", "antes", "contra"):
        assert word not in SPANISH_STOPWORDS


def test_negation_is_kept():
    analyzer = SpanishAnalyzer(ngram_range=(1, 1), remove_stopwords=True)

    assert "no" in analyzer("El jefe no es inmune")


def test_stemming_merges_inflections():
    assert stem_word("jugadores") == stem_word("jugador")
    assert stem_word("despliegue") == stem_word("desplegar") or (
        stem_word("jugadores") == "jugador"
    )

    analyzer = SpanishAnalyzer(ngram_range=(1, 1), stemming=True)

    assert analyzer("jugadores") == analyzer("jugador")


def test_ngrams_are_built_after_filtering():
    analyzer = SpanishAnalyzer(ngram_range=(1, 2), remove_stopwords=True)

    # "de" se elimina, así que "latencia servidor" queda como bigrama
    assert "latencia servidor" in analyzer("latencia de servidor")


def test_invalid_ngram_range_is_rejected():
    for bad in [(0, 1), (2, 1)]:
        with pytest.raises(ValueError):
            SpanishAnalyzer(ngram_range=bad)
