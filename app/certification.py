"""
Certificación funcional del sistema de búsqueda (EVA-04).

Se certifica el sistema tal como lo usa la API: ``POST /search`` sobre el
índice que construye ``app.search_api.get_search_index`` (corpus original
más los documentos registrados con clasificación guardada), con la
configuración ``SELECTED_CONFIG`` elegida en EVA-03.

Cada control tiene un criterio explícito y una gravedad:

- ``blocking=True``: si falla, el sistema NO se certifica.
- ``blocking=False``: si falla, se certifica CON OBSERVACIONES y el
  hallazgo queda documentado.

Los umbrales de ``CRITERIA`` son una propuesta (el campo de criterios de
aceptación de la tarea estaba vacío) y se ajustan en un solo lugar.

Las verificaciones que usan la base de datos corren en un entorno
temporal (SQLite y carpeta de documentos propias) y restauran el estado
global al terminar; no tocan los datos reales.
"""

import json
import os
import re
import tempfile
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

import app.search as search_module
from app.database.base import Base
from app.database.connection import create_database_engine, get_db
from app.database.models import Department, Document
from app.evaluation import (
    EVALUATION_DIR,
    ROOT,
    evaluate,
    load_queries,
    load_relevance,
)
from app.main import app
from app.optimization import paired_bootstrap
from app.search import BASELINE_CONFIG, SELECTED_CONFIG, build_search_index
from app.search_api import get_search_index

KS = (1, 3, 5, 10)

CRITERIA = {
    # Calidad de recuperación (conjunto de evaluación EVA-01)
    "min_ndcg5": 0.85,
    "min_mrr": 0.90,
    "min_hit5": 0.95,
    "min_recall5": 0.80,
    "reproducibility_tolerance": 0.001,  # contra el reporte de EVA-03
    "category_regression_tolerance": 0.02,  # contra la línea base
    "min_category_ndcg5": 0.75,
    "max_false_positive_rate": 0.25,
    "isolation_tolerance": 0.02,  # al registrar documentos nuevos
    # Operación
    "max_p95_ms": 100.0,
    "max_build_seconds": 5.0,
    "top_k_max": 50,
}

DEPARTMENTS = [
    "diseno", "ingenieria", "audiovisual",
    "calidad", "operacion", "negocio",
]

PROBE_TEXT = (
    "El zafiro cuántico del módulo de telemetría: guía técnica de "
    "integración continua y control de versiones con Perforce para el "
    "equipo de ingeniería de software."
)
PROBE_QUERY = "zafiro cuántico telemetría"
PROBE_FILENAME = "zafiro.txt"

README = ROOT / "README.md"


# ---------------------------------------------------------------------------
# Resultado de un control
# ---------------------------------------------------------------------------

@dataclass
class CheckResult:
    check_id: str
    area: str
    title: str
    criterion: str
    measured: str
    passed: bool
    blocking: bool
    note: str = ""

    def to_dict(self):
        return asdict(self)


def verdict(results):
    """NO CERTIFICADO / CERTIFICADO CON OBSERVACIONES / CERTIFICADO."""
    if any(not r.passed and r.blocking for r in results):
        return "NO CERTIFICADO"

    if any(not r.passed for r in results):
        return "CERTIFICADO CON OBSERVACIONES"

    return "CERTIFICADO"


def _check(check_id, area, title, criterion, blocking, function):
    """Ejecuta un control; una excepción cuenta como fallo, no como caída."""
    try:
        passed, measured, note = function()
    except Exception as error:  # noqa: BLE001 - se reporta como evidencia
        passed = False
        measured = f"error: {type(error).__name__}: {error}"[:240]
        note = ""

    return CheckResult(
        check_id, area, title, criterion, measured,
        bool(passed), blocking, note,
    )


# ---------------------------------------------------------------------------
# Entorno temporal para probar la API y la base de datos
# ---------------------------------------------------------------------------

class Sandbox:
    """
    Base SQLite y carpeta de documentos temporales conectadas a la API.

    ``migrated=False`` deja la base sin tablas, como un arranque en frío
    sin haber aplicado las migraciones.
    """

    def __init__(self, migrated=True):
        self.migrated = migrated

    def __enter__(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)

        self.engine = create_database_engine(root / "certification.sqlite3")
        self.sessions = sessionmaker(
            bind=self.engine, autoflush=False, expire_on_commit=False
        )

        if self.migrated:
            Base.metadata.create_all(self.engine)
            with self.sessions() as session:
                session.add_all(
                    Department(code=code, name=code)
                    for code in DEPARTMENTS
                )
                session.commit()

        self.documents_dir = root / "documents"
        self._previous_env = os.environ.get("DOCUMENTS_DIR")
        os.environ["DOCUMENTS_DIR"] = str(self.documents_dir)

        self._previous_session = search_module.SessionLocal
        search_module.SessionLocal = self.sessions

        def override_get_db():
            with self.sessions() as session:
                yield session

        app.dependency_overrides[get_db] = override_get_db
        get_search_index.cache_clear()

        self.client = TestClient(app, raise_server_exceptions=False)
        return self

    def __exit__(self, *exc_info):
        app.dependency_overrides.pop(get_db, None)
        search_module.SessionLocal = self._previous_session

        if self._previous_env is None:
            os.environ.pop("DOCUMENTS_DIR", None)
        else:
            os.environ["DOCUMENTS_DIR"] = self._previous_env

        get_search_index.cache_clear()
        self.engine.dispose()
        self._tmp.cleanup()

    # -- operaciones -------------------------------------------------------

    def search(self, query, top_k=5):
        return self.client.post(
            "/search", json={"query": query, "top_k": top_k}
        )

    def results(self, query, top_k=10):
        response = self.search(query, top_k)
        assert response.status_code == 200, response.text
        return response.json()["results"]

    def probe_hits(self):
        return [
            r for r in self.results(PROBE_QUERY)
            if r["filename"] == PROBE_FILENAME
        ]

    def upload(self, filename, content):
        if isinstance(content, str):
            content = content.encode("utf-8")

        response = self.client.post(
            "/registry/documents",
            files={"file": (filename, content, "text/plain")},
        )
        assert response.status_code == 201, response.text
        return response.json()

    def classify(self, document_id):
        return self.client.post(
            f"/registry/documents/{document_id}/classifications"
        )

    def restart(self):
        """Simula reiniciar la API: se pierde el índice en memoria."""
        get_search_index.cache_clear()

    def set_status(self, document_id, status):
        with self.sessions() as session:
            session.get(Document, document_id).document_status = status
            session.commit()
        get_search_index.cache_clear()

    def physical_path(self, document_id):
        return self.documents_dir / f"{document_id}.txt"


# ---------------------------------------------------------------------------
# Escenarios (se ejecutan una vez y alimentan varios controles)
# ---------------------------------------------------------------------------

def _quality_context():
    queries = load_queries()
    relevance = load_relevance()
    index = build_search_index()  # solo corpus, configuración final

    return {
        "queries": queries,
        "relevance": relevance,
        "index": index,
        "final": evaluate(
            index.search, queries, relevance, ks=KS
        ),
        "baseline": evaluate(
            build_search_index(config=BASELINE_CONFIG).search,
            queries, relevance, ks=KS,
        ),
    }


STRUCTURE_QUERIES = [
    "matchmaking",
    "¿Cómo se despliega por etapas y con qué alertas?",
    "TKT-5531",
    "ADR-014",
    "el juego va lento cuando hay muchos enemigos en pantalla",
    "retención de jugadores en cooperativo",
    "reversión de despliegue",
    "paleta de colores",
]

ROBUSTNESS_INPUTS = {
    "20 000 caracteres": "latencia " * 2300,
    "200 000 caracteres": "a b " * 50000,
    "SQL": "'; DROP TABLE documents; --",
    "HTML": "<script>alert(1)</script>",
    "unicode CJK": "日本語のクエリ",
    "emoji": "🙂🙂🙂",
    "byte nulo": "\x00",
    "números": "1.4 2026-12-03",
    "una letra": "a",
}

BLANK_INPUTS = ["   ", "\t\n"]


def _api_scenario():
    obs = {}

    with Sandbox() as box:
        obs["config_is_selected"] = (
            get_search_index().config == SELECTED_CONFIG
        )

        # Estructura de respuesta
        problems = []
        for query in STRUCTURE_QUERIES:
            response = box.search(query, 10)
            if response.status_code != 200:
                problems.append(f"{query!r}: HTTP {response.status_code}")
                continue

            body = response.json()
            results = body["results"]
            scores = [r["score"] for r in results]
            ids = [r["document_id"] for r in results]

            if body["query"] != query:
                problems.append(f"{query!r}: query alterada")
            if body["total_results"] != len(results):
                problems.append(f"{query!r}: total_results incoherente")
            if scores != sorted(scores, reverse=True):
                problems.append(f"{query!r}: scores no descendentes")
            if any(not 0 < s <= 1 for s in scores):
                problems.append(f"{query!r}: score fuera de (0, 1]")
            if len(ids) != len(set(ids)):
                problems.append(f"{query!r}: documentos repetidos")
            for r in results:
                if set(r) != {
                    "document_id", "filename", "department",
                    "title", "score",
                }:
                    problems.append(f"{query!r}: campos inesperados")
                    break
                if r["department"] not in DEPARTMENTS:
                    problems.append(f"{query!r}: departamento inválido")
                    break
                if not r["filename"] or not r["title"]:
                    problems.append(f"{query!r}: campo vacío")
                    break

        obs["structure_problems"] = problems

        # top_k
        top_k_problems = []
        for top_k in (1, 3, 10, CRITERIA["top_k_max"]):
            response = box.search("despliegue", top_k)
            if response.status_code != 200:
                top_k_problems.append(f"top_k={top_k}: {response.status_code}")
            elif len(response.json()["results"]) > top_k:
                top_k_problems.append(f"top_k={top_k}: devuelve de más")

        invalid = [
            {"query": "despliegue", "top_k": 0},
            {"query": "despliegue", "top_k": CRITERIA["top_k_max"] + 1},
            {"query": "despliegue", "top_k": -1},
            {"query": "despliegue", "top_k": "abc"},
            {"query": ""},
            {"top_k": 3},
        ]
        for payload in invalid:
            status = box.client.post("/search", json=payload).status_code
            if status != 422:
                top_k_problems.append(f"{payload}: HTTP {status}")
        obs["top_k_problems"] = top_k_problems

        # Determinismo (incluye reconstruir el índice)
        runs = []
        for _ in range(3):
            runs.append(box.search("matchmaking", 10).json())
        box.restart()
        runs.append(box.search("matchmaking", 10).json())
        obs["deterministic"] = all(run == runs[0] for run in runs)

        # Invariancia a mayúsculas y acentos
        def ids(query):
            return [r["document_id"] for r in box.results(query)]

        pairs = [
            ("MATCHMAKING", "matchmaking"),
            ("autenticación de jugadores", "AUTENTICACION DE JUGADORES"),
            ("Reversión de despliegue", "reversion de despliegue"),
        ]
        obs["invariance_failures"] = [
            f"{a!r} != {b!r}" for a, b in pairs if ids(a) != ids(b)
        ]

        # Robustez ante entradas extrañas
        obs["robustness_failures"] = []
        for label, text in ROBUSTNESS_INPUTS.items():
            status = box.search(text, 3).status_code
            if status != 200:
                obs["robustness_failures"].append(f"{label}: HTTP {status}")

        # Consultas en blanco
        obs["blank_statuses"] = {
            repr(text): box.search(text, 3).status_code
            for text in BLANK_INPUTS
        }

        # Rendimiento
        box.restart()
        started = time.perf_counter()
        get_search_index()
        obs["build_seconds"] = time.perf_counter() - started

        timings = []
        for _ in range(3):
            for query in load_queries():
                started = time.perf_counter()
                box.search(query.query, 10)
                timings.append((time.perf_counter() - started) * 1000)
        timings.sort()
        obs["p95_ms"] = timings[int(len(timings) * 0.95)]
        obs["median_ms"] = timings[len(timings) // 2]
        obs["requests"] = len(timings)

        # Rutas disponibles
        obs["paths"] = sorted(app.openapi()["paths"])
        obs["documents_status"] = box.client.get("/documents").status_code

    return obs


def _dat04_scenario(corpus_ndcg5):
    obs = {}
    incoming = ROOT / "data" / "incoming"

    with Sandbox() as box:
        obs["before_upload"] = box.probe_hits()

        document = box.upload(PROBE_FILENAME, PROBE_TEXT)
        document_id = document["id"]
        obs["upload_status"] = document["document_status"]
        obs["upload_searchable"] = document["is_searchable"]
        obs["after_upload"] = box.probe_hits()

        classification = box.classify(document_id)
        obs["classify_http"] = classification.status_code
        obs["classify_department"] = (
            classification.json().get("predicted_department")
            if classification.status_code == 201 else None
        )
        obs["after_classify"] = box.probe_hits()

        with box.sessions() as session:
            stored = session.get(Document, document_id)
            obs["db_status"] = stored.document_status
            obs["db_searchable"] = stored.is_searchable

        box.restart()
        obs["after_restart"] = box.probe_hits()

        # Aislamiento: documentos reales de ejemplo no deben degradar
        # la búsqueda sobre el corpus original.
        extra = 0
        for sample in sorted(incoming.glob("*.txt")):
            registered = box.upload(sample.name, sample.read_bytes())
            if box.classify(registered["id"]).status_code == 201:
                extra += 1
        obs["extra_registered"] = extra

        queries, relevance = load_queries(), load_relevance()
        with_uploads = evaluate(
            get_search_index().search, queries, relevance, ks=KS
        )
        obs["isolation_ndcg5"] = with_uploads.summary()["ndcg@5"]
        obs["corpus_ndcg5"] = corpus_ndcg5

        # Estados que deben excluir el documento
        box.set_status(document_id, "rejected")
        obs["rejected"] = box.probe_hits()
        box.set_status(document_id, "archived")
        obs["archived"] = box.probe_hits()
        box.set_status(document_id, "pending")
        obs["restored"] = box.probe_hits()

        # Integridad del archivo físico
        path = box.physical_path(document_id)
        original = path.read_bytes()
        path.write_bytes(original + b" alterado")
        box.restart()
        obs["tampered_status"] = box.search(PROBE_QUERY).status_code
        obs["tampered"] = (
            box.probe_hits() if obs["tampered_status"] == 200 else None
        )
        path.write_bytes(original)
        path.unlink()
        box.restart()
        obs["deleted_status"] = box.search(PROBE_QUERY).status_code
        obs["deleted"] = (
            box.probe_hits() if obs["deleted_status"] == 200 else None
        )

    return obs


def _cold_start_scenario():
    with Sandbox(migrated=False) as box:
        return box.search("matchmaking", 3).status_code


def _human_validation_evidence():
    """Busca rutas o código que registren validaciones humanas."""
    routes = []
    for path in app.openapi()["paths"]:
        if re.search(r"validat|validar|validaci", path, re.IGNORECASE):
            routes.append(path)

    writers = []
    for source in (ROOT / "app").rglob("*.py"):
        if source.name == "models.py" or "migrations" in source.parts:
            continue
        text = source.read_text(encoding="utf-8")
        if re.search(r"Validation\(", text) and re.search(
            r"confirmed|corrected", text
        ):
            writers.append(source.name)

    return routes, writers


def _readme_text():
    return README.read_text(encoding="utf-8") if README.is_file() else ""


# ---------------------------------------------------------------------------
# Certificación completa
# ---------------------------------------------------------------------------

def run_certification():
    """Ejecuta todos los controles y devuelve la lista de resultados."""
    results = []
    q = _quality_context()
    final = q["final"]
    baseline = q["baseline"]
    summary = final.summary()
    cfg = CRITERIA

    area_q = "Calidad de recuperación"
    area_a = "Contrato de la API"
    area_i = "Indexación de documentos registrados (DAT-04)"
    area_o = "Operación"

    def ndcg_ci():
        values = [r.metrics["ndcg@5"] for r in final.per_query]
        _, low, high = paired_bootstrap(values)
        return low, high

    # -- Calidad ------------------------------------------------------------

    def cal_ndcg():
        low, high = ndcg_ci()
        value = summary["ndcg@5"]
        return (
            value >= cfg["min_ndcg5"],
            f"{value:.3f} (IC 95 % [{low:.3f}, {high:.3f}])",
            "El umbral se evalúa sobre el valor puntual; con "
            f"{len(final.per_query)} consultas el intervalo es amplio."
            if low < cfg["min_ndcg5"] else "",
        )

    def threshold(metric, minimum):
        def run():
            value = summary[metric]
            return value >= minimum, f"{value:.3f}", ""
        return run

    def cal_reproducible():
        path = EVALUATION_DIR / "reports" / "selected_search_config.json"
        payload = json.loads(path.read_text(encoding="utf-8"))
        reported = payload["selected"]["ndcg@5"]
        same_config = payload["config"] == SELECTED_CONFIG.to_dict()
        gap = abs(summary["ndcg@5"] - reported)
        return (
            same_config and gap <= cfg["reproducibility_tolerance"],
            f"reporte EVA-03 {reported:.4f}, ahora {summary['ndcg@5']:.4f} "
            f"(diferencia {gap:.4f}); configuración "
            f"{'igual' if same_config else 'DISTINTA'}",
            "",
        )

    def cal_categories():
        worse = []
        for category in baseline.categories():
            now = final.summary(category)["ndcg@5"]
            before = baseline.summary(category)["ndcg@5"]
            if now < before - cfg["category_regression_tolerance"]:
                worse.append(f"{category} ({before:.3f} → {now:.3f})")
        return (
            not worse,
            "ninguna categoría empeora" if not worse else "; ".join(worse),
            "",
        )

    def cal_coverage():
        corpus_files = len(list((ROOT / "data" / "corpus").rglob("*.txt")))
        indexed = len(q["index"].documents)
        missing = []
        for document in q["index"].documents:
            top = [
                r["document_id"]
                for r in q["index"].search(document.title, 5)
            ]
            if document.document_id not in top:
                missing.append(document.document_id)
        return (
            indexed == corpus_files and not missing,
            f"{indexed}/{corpus_files} documentos indexados; "
            f"{indexed - len(missing)}/{indexed} se recuperan en el "
            "top 5 con su propio título",
            ", ".join(missing),
        )

    def cal_dataset():
        indexed = {d.document_id for d in q["index"].documents}
        unknown = sorted(
            {doc for judged in q["relevance"].values() for doc in judged}
            - indexed
        )
        return (
            not unknown,
            f"{len(q['queries'])} consultas; "
            f"{len(unknown)} juicios apuntan a documentos inexistentes",
            ", ".join(unknown),
        )

    def cal_false_positives():
        rate = final.false_positive_rate()
        return (
            rate <= cfg["max_false_positive_rate"],
            f"{rate:.0%} de {len(final.no_answer)} consultas fuera de "
            "dominio devuelven resultados",
            "Limitación conocida de TF-IDF (EVA-03): ningún umbral de "
            "score separa consultas fuera de dominio de las legítimas.",
        )

    def cal_weak_categories():
        weak = [
            f"{c} ({final.summary(c)['ndcg@5']:.3f})"
            for c in final.categories()
            if final.summary(c)["ndcg@5"] < cfg["min_category_ndcg5"]
        ]
        return (
            not weak,
            "todas ≥ umbral" if not weak else "; ".join(weak),
            "La brecha de vocabulario no se resuelve con ajustes léxicos; "
            "requiere búsqueda semántica.",
        )

    def cal_numeric_tokens():
        hits = len(q["index"].search("1.4", 5))
        return (
            hits > 0,
            f"la consulta «1.4» devuelve {hits} resultados",
            "El tokenizador descarta tokens de un carácter, de modo que "
            "versiones como «1.4» no se pueden buscar solas.",
        )

    results += [
        _check("CAL-01", area_q, "nDCG@5 global",
               f"≥ {cfg['min_ndcg5']}", True, cal_ndcg),
        _check("CAL-02", area_q, "MRR global",
               f"≥ {cfg['min_mrr']}", True,
               threshold("mrr", cfg["min_mrr"])),
        _check("CAL-03", area_q, "HitRate@5 global",
               f"≥ {cfg['min_hit5']}", True,
               threshold("hit_rate@5", cfg["min_hit5"])),
        _check("CAL-04", area_q, "Recall@5 global",
               f"≥ {cfg['min_recall5']}", True,
               threshold("recall@5", cfg["min_recall5"])),
        _check("CAL-05", area_q, "Reproduce los resultados de EVA-03",
               f"misma configuración y nDCG@5 a ±"
               f"{cfg['reproducibility_tolerance']}", True,
               cal_reproducible),
        _check("CAL-06", area_q, "Sin regresión por categoría frente a la línea base",
               f"nDCG@5 no baja más de {cfg['category_regression_tolerance']}",
               True, cal_categories),
        _check("CAL-07", area_q, "Cobertura del corpus",
               "48 de 48 documentos indexados y recuperables por su título",
               True, cal_coverage),
        _check("CAL-08", area_q, "Conjunto de evaluación consistente con el corpus",
               "todo juicio apunta a un documento indexado", True,
               cal_dataset),
        _check("CAL-09", area_q, "Falsos positivos en consultas fuera de dominio",
               f"≤ {cfg['max_false_positive_rate']:.0%}", False,
               cal_false_positives),
        _check("CAL-10", area_q, "Calidad mínima por categoría",
               f"nDCG@5 ≥ {cfg['min_category_ndcg5']} en cada categoría",
               False, cal_weak_categories),
        _check("CAL-11", area_q, "Consultas con números de versión",
               "«1.4» devuelve al menos un resultado", False,
               cal_numeric_tokens),
    ]

    # -- API ----------------------------------------------------------------

    try:
        api = _api_scenario()
        api_error = None
    except Exception as error:  # noqa: BLE001
        api, api_error = {}, f"{type(error).__name__}: {error}"[:240]

    def from_api(function):
        def run():
            if api_error:
                return False, f"no se pudo ejecutar el escenario: {api_error}", ""
            return function()
        return run

    def problems(key, ok_text):
        def run():
            found = api[key]
            return not found, ok_text if not found else "; ".join(found), ""
        return run

    def api_blank():
        statuses = api["blank_statuses"]
        bad = {k: v for k, v in statuses.items() if not 400 <= v < 500}
        return (
            not bad,
            "; ".join(f"{k} → HTTP {v}" for k, v in statuses.items()),
            "Una consulta en blanco provoca error 500 en lugar de 422. "
            "Se origina en DocumentSearchIndex.search (ValueError) que "
            "la API no captura; la interfaz web ya lo evita.",
        )

    def api_performance():
        ok = (
            api["p95_ms"] <= cfg["max_p95_ms"]
            and api["build_seconds"] <= cfg["max_build_seconds"]
        )
        return (
            ok,
            f"p95 {api['p95_ms']:.1f} ms, mediana {api['median_ms']:.1f} ms "
            f"({api['requests']} solicitudes); índice en "
            f"{api['build_seconds']:.2f} s",
            "Medido en este entorno; varía entre corridas y equipos.",
        )

    results += [
        _check("API-01", area_a, "La API usa la configuración final",
               "el índice de la API usa SELECTED_CONFIG", True,
               from_api(lambda: (
                   api["config_is_selected"],
                   "SELECTED_CONFIG" if api["config_is_selected"]
                   else "otra configuración", ""))),
        _check("API-02", area_a, "Estructura y coherencia de la respuesta",
               "campos exactos, scores en (0, 1] y descendentes, sin "
               "documentos repetidos, total_results coherente", True,
               from_api(problems("structure_problems",
                                 f"{len(STRUCTURE_QUERIES)} consultas correctas"))),
        _check("API-03", area_a, "Validación de top_k y consulta",
               f"top_k respetado hasta {cfg['top_k_max']}; entradas "
               "inválidas devuelven 422", True,
               from_api(problems("top_k_problems", "correcto"))),
        _check("API-04", area_a, "Determinismo",
               "mismo resultado al repetir y al reconstruir el índice", True,
               from_api(lambda: (
                   api["deterministic"],
                   "idéntico en 4 ejecuciones" if api["deterministic"]
                   else "resultados distintos", ""))),
        _check("API-05", area_a, "Invariancia a mayúsculas y acentos",
               "mismos documentos con y sin mayúsculas/acentos", True,
               from_api(problems("invariance_failures", "3 pares equivalentes"))),
        _check("API-06", area_a, "Robustez ante entradas extrañas",
               "HTTP 200 sin error con texto largo, SQL, HTML, unicode, "
               "emoji, byte nulo y números", True,
               from_api(problems("robustness_failures",
                                 f"{len(ROBUSTNESS_INPUTS)} entradas sin error"))),
        _check("API-07", area_a, "Consulta en blanco",
               "responde 4xx, nunca 500", False, from_api(api_blank)),
        _check("API-08", area_a, "Rendimiento",
               f"p95 ≤ {cfg['max_p95_ms']:.0f} ms e índice en "
               f"≤ {cfg['max_build_seconds']:.0f} s", True,
               from_api(api_performance)),
    ]

    # -- Indexación (DAT-04) ------------------------------------------------

    try:
        flow = _dat04_scenario(summary["ndcg@5"])
        flow_error = None
    except Exception as error:  # noqa: BLE001
        flow, flow_error = {}, f"{type(error).__name__}: {error}"[:240]

    def from_flow(function):
        def run():
            if flow_error:
                return False, f"no se pudo ejecutar el escenario: {flow_error}", ""
            return function()
        return run

    def idx_not_visible():
        ok = (
            not flow["before_upload"] and not flow["after_upload"]
            and flow["upload_searchable"] == 0
        )
        return (
            ok,
            f"estado {flow['upload_status']}, buscable={flow['upload_searchable']}; "
            f"apariciones antes de clasificar: {len(flow['after_upload'])}",
            "",
        )

    def idx_visible():
        hits = flow["after_classify"]
        department = hits[0]["department"] if hits else None
        ok = (
            flow["classify_http"] == 201 and len(hits) == 1
            and department == flow["classify_department"]
        )
        return (
            ok,
            f"clasificación HTTP {flow['classify_http']} → "
            f"{flow['classify_department']}; en búsqueda: "
            f"{department or 'no aparece'}; BD: {flow['db_status']}/"
            f"buscable={flow['db_searchable']}",
            "El índice se actualiza al guardar la clasificación "
            "(get_search_index.cache_clear) sin esperar validación humana.",
        )

    def idx_persistent():
        return (
            len(flow["after_restart"]) == 1,
            "tras vaciar el índice en memoria el documento "
            + ("reaparece" if flow["after_restart"] else "no reaparece"),
            "",
        )

    def idx_archived():
        return (
            not flow["archived"] and len(flow["restored"]) == 1,
            f"archivado: {len(flow['archived'])} apariciones; "
            f"al restaurar: {len(flow['restored'])}",
            "",
        )

    def idx_integrity():
        ok = (
            flow["tampered_status"] == 200 and flow["deleted_status"] == 200
            and not flow["tampered"] and not flow["deleted"]
        )
        return (
            ok,
            f"archivo alterado → HTTP {flow['tampered_status']}, "
            f"{len(flow['tampered'] or [])} apariciones; archivo borrado → "
            f"HTTP {flow['deleted_status']}, {len(flow['deleted'] or [])} apariciones",
            "",
        )

    def idx_isolation():
        gap = flow["corpus_ndcg5"] - flow["isolation_ndcg5"]
        return (
            flow["extra_registered"] > 0 and gap <= cfg["isolation_tolerance"],
            f"con {flow['extra_registered']} documentos registrados "
            f"nDCG@5 = {flow['isolation_ndcg5']:.3f} "
            f"(solo corpus: {flow['corpus_ndcg5']:.3f})",
            "",
        )

    def idx_rejected():
        return (
            not flow["rejected"],
            f"documento con estado «rejected»: {len(flow['rejected'])} "
            "apariciones en búsqueda",
            "load_registered_uploads solo excluye el estado «archived». "
            "Hoy ninguna ruta asigna «rejected», pero cuando exista la "
            "validación humana estos documentos seguirían apareciendo.",
        )

    def idx_validation():
        routes, writers = _human_validation_evidence()
        return (
            bool(routes or writers),
            "rutas de validación: "
            + (", ".join(routes) if routes else "ninguna")
            + "; código que registra validaciones: "
            + (", ".join(writers) if writers else "ninguno"),
            "La tabla validations y el estado «validated» existen, pero "
            "no hay código que cree validaciones «confirmed»/«corrected» "
            "ni cambie el estado del documento.",
        )

    results += [
        _check("IDX-01", area_i, "Un documento cargado sin clasificar no se busca",
               "no aparece en la búsqueda y queda no buscable", True,
               from_flow(idx_not_visible)),
        _check("IDX-02", area_i, "Al guardar la clasificación se indexa de inmediato",
               "aparece una vez, con el departamento predicho por el SVM",
               True, from_flow(idx_visible)),
        _check("IDX-03", area_i, "Persistencia del índice",
               "tras reiniciar la API el documento sigue apareciendo",
               True, from_flow(idx_persistent)),
        _check("IDX-04", area_i, "Documentos archivados",
               "no aparecen; reaparecen al restaurarlos", True,
               from_flow(idx_archived)),
        _check("IDX-05", area_i, "Integridad del archivo físico",
               "un archivo alterado o borrado se excluye sin error", True,
               from_flow(idx_integrity)),
        _check("IDX-06", area_i, "Aislamiento del corpus original",
               f"registrar documentos no baja el nDCG@5 más de "
               f"{cfg['isolation_tolerance']}", True,
               from_flow(idx_isolation)),
        _check("IDX-07", area_i, "Documentos rechazados",
               "un documento «rejected» no aparece en la búsqueda", False,
               from_flow(idx_rejected)),
        _check("IDX-08", area_i, "Existe la validación humana",
               "hay ruta o código que registre validaciones confirmed/corrected",
               False, from_flow(idx_validation)),
    ]

    # -- Operación ----------------------------------------------------------

    def ops_cold_start():
        status = _cold_start_scenario()
        documented = bool(
            re.search(r"alembic\s+upgrade", _readme_text(), re.IGNORECASE)
        )
        return (
            status == 200 or documented,
            f"base sin migrar: /search responde HTTP {status}; "
            f"README documenta «alembic upgrade»: "
            f"{'sí' if documented else 'no'}",
            "Con la base vacía la API consulta la tabla documents y falla "
            "para todas las consultas, incluidas las del corpus original. "
            "Se resuelve documentando (y ejecutando) «alembic upgrade head» "
            "antes de iniciar, o haciendo que la búsqueda ignore la base "
            "cuando no está migrada.",
        )

    def ops_documented_routes():
        documented = "8000/documents " in _readme_text() or bool(
            re.search(r"8000/documents(?![/\w])", _readme_text())
        )
        exists = "/documents" in api.get("paths", [])
        return (
            (not documented) or exists,
            f"README documenta GET /documents: "
            f"{'sí' if documented else 'no'}; la ruta "
            f"{'existe' if exists else 'no existe (HTTP '+str(api.get('documents_status'))+')'}",
            "En app/main.py la función get_documents perdió su decorador "
            "@app.get(\"/documents\").",
        )

    results += [
        _check("OPS-01", area_o, "Arranque en frío",
               "con la base sin migrar /search responde, o el README "
               "documenta cómo migrar", True, ops_cold_start),
        _check("OPS-02", area_o, "Rutas documentadas en el README",
               "GET /documents existe si el README lo documenta", False,
               from_api(ops_documented_routes)),
    ]

    return results
