import csv
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EVAL_DIR = ROOT / "data/evaluation"
CORPUS = ROOT / "data/corpus"

CATEGORIES = {
    "palabra_clave",
    "lenguaje_natural",
    "parafrasis_sinonimo",
    "multi_documento",
    "sin_respuesta",
}
DEPARTMENTS = {
    "diseno",
    "ingenieria",
    "audiovisual",
    "calidad",
    "operacion",
    "negocio",
}


def read_csv(name):
    with open(EVAL_DIR / name, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def corpus_documents():
    """document_id (nombre sin extensión) -> departamento."""
    return {
        path.stem: path.parent.name
        for path in CORPUS.rglob("*.txt")
    }


def corpus_codes():
    """document_id -> código ID del encabezado (por ejemplo DIS-01)."""
    codes = {}
    for path in CORPUS.rglob("*.txt"):
        first_line = path.read_text(encoding="utf-8").splitlines()[0]
        codes[path.stem] = first_line.split(":", 1)[1].strip()
    return codes


def test_files_have_expected_columns():
    queries = read_csv("search_queries.csv")
    relevance = read_csv("search_relevance.csv")

    assert list(queries[0]) == [
        "query_id", "query", "category", "expects_results", "notes",
    ]
    assert list(relevance[0]) == [
        "query_id", "document_id", "document_code",
        "relevance", "justification",
    ]


def test_queries_are_valid_and_unique():
    queries = read_csv("search_queries.csv")

    ids = [q["query_id"] for q in queries]
    texts = [q["query"].strip().lower() for q in queries]

    assert len(queries) >= 30
    assert len(ids) == len(set(ids))
    assert len(texts) == len(set(texts))
    assert all(text for text in texts)

    for q in queries:
        assert q["category"] in CATEGORIES
        assert q["expects_results"] in {"true", "false"}


def test_every_category_is_represented():
    queries = read_csv("search_queries.csv")

    assert {q["category"] for q in queries} == CATEGORIES


def test_relevance_references_existing_queries_and_documents():
    queries = {q["query_id"] for q in read_csv("search_queries.csv")}
    documents = corpus_documents()
    codes = corpus_codes()

    for row in read_csv("search_relevance.csv"):
        assert row["query_id"] in queries
        assert row["document_id"] in documents
        assert row["document_code"] == codes[row["document_id"]]
        assert row["relevance"] in {"1", "2"}
        assert row["justification"].strip()


def test_no_duplicate_query_document_pairs():
    pairs = [
        (row["query_id"], row["document_id"])
        for row in read_csv("search_relevance.csv")
    ]

    assert len(pairs) == len(set(pairs))


def test_expects_results_matches_relevance_judgments():
    queries = read_csv("search_queries.csv")
    relevance = read_csv("search_relevance.csv")

    best = {}
    for row in relevance:
        best[row["query_id"]] = max(
            best.get(row["query_id"], 0), int(row["relevance"])
        )

    for q in queries:
        if q["expects_results"] == "true":
            assert best.get(q["query_id"]) == 2, q["query_id"]
        else:
            assert q["query_id"] not in best, q["query_id"]


def test_all_departments_have_relevant_documents():
    documents = corpus_documents()
    relevance = read_csv("search_relevance.csv")

    covered = {
        documents[row["document_id"]]
        for row in relevance
        if row["relevance"] == "2"
    }

    assert covered == DEPARTMENTS
