import os

import pytest

import app.search as search_module
from app import certification
from app.certification import (
    CheckResult,
    Sandbox,
    run_certification,
    verdict,
)
from app.main import app
from app.search import BASELINE_CONFIG, DocumentSearchIndex
from app.search_api import get_search_index

EXPECTED_IDS = [
    "CAL-01", "CAL-02", "CAL-03", "CAL-04", "CAL-05", "CAL-06",
    "CAL-07", "CAL-08", "CAL-09", "CAL-10", "CAL-11",
    "API-01", "API-02", "API-03", "API-04", "API-05", "API-06",
    "API-07", "API-08",
    "IDX-01", "IDX-02", "IDX-03", "IDX-04", "IDX-05", "IDX-06",
    "IDX-07", "IDX-08",
    "OPS-01", "OPS-02",
]

# Hallazgos abiertos conocidos (ver data/evaluation/reports/
# search_certification.md). Estos controles deben seguir fallando hasta
# que se corrija el problema; cuando alguno pase, la prueba avisa para
# que se quite de esta lista.
KNOWN_OPEN_ISSUES = {
    "CAL-09",  # falsos positivos fuera de dominio
    "CAL-10",  # categoría de paráfrasis por debajo del mínimo
    "CAL-11",  # «1.4» no devuelve resultados
    "API-07",  # consulta en blanco -> 500
    "IDX-07",  # estado rejected sigue siendo buscable
    "IDX-08",  # no hay validación humana en el código recibido
    "OPS-01",  # arranque en frío sin migraciones -> 500
    "OPS-02",  # GET /documents sin decorador
}


@pytest.fixture(scope="module")
def results():
    return {r.check_id: r for r in run_certification()}


def test_certification_runs_every_expected_check(results):
    assert sorted(results) == sorted(EXPECTED_IDS)


@pytest.mark.parametrize("check_id", EXPECTED_IDS)
def test_check_has_expected_status(results, check_id):
    result = results[check_id]

    if check_id in KNOWN_OPEN_ISSUES:
        assert not result.passed, (
            f"{check_id} ahora cumple ({result.measured}). "
            "Quítalo de KNOWN_OPEN_ISSUES."
        )
    else:
        assert result.passed, f"{check_id} falló: {result.measured}"


def make(check_id, passed, blocking):
    return CheckResult(check_id, "a", "t", "c", "m", passed, blocking)


def test_verdict_logic():
    assert verdict([make("1", True, True)]) == "CERTIFICADO"
    assert (
        verdict([make("1", True, True), make("2", False, False)])
        == "CERTIFICADO CON OBSERVACIONES"
    )
    assert (
        verdict([make("1", False, True), make("2", False, False)])
        == "NO CERTIFICADO"
    )


def test_sandbox_restores_global_state():
    session_before = search_module.SessionLocal
    env_before = os.environ.get("DOCUMENTS_DIR")
    overrides_before = dict(app.dependency_overrides)

    with Sandbox() as box:
        assert search_module.SessionLocal is box.sessions
        assert os.environ["DOCUMENTS_DIR"] == str(box.documents_dir)

    assert search_module.SessionLocal is session_before
    assert os.environ.get("DOCUMENTS_DIR") == env_before
    assert app.dependency_overrides == overrides_before


def test_sandbox_does_not_touch_the_real_database():
    from app.database.connection import get_database_path

    path = get_database_path()

    def fingerprint():
        if not path.exists():
            return None
        stat = path.stat()
        return stat.st_size, stat.st_mtime_ns

    before = fingerprint()

    with Sandbox() as box:
        registered = box.upload("nota.txt", "Documento sobre software.")
        box.classify(registered["id"])
        box.search("software")

    assert fingerprint() == before


# --- Inyección de fallos: los controles deben detectar un sistema roto -------

def test_certification_detects_regression_to_baseline(monkeypatch):
    original = certification.build_search_index

    def regressed(*args, **kwargs):
        kwargs.setdefault("config", BASELINE_CONFIG)
        return original(*args, **kwargs)

    monkeypatch.setattr(certification, "build_search_index", regressed)

    found = {r.check_id: r for r in run_certification()}

    assert not found["CAL-01"].passed
    assert not found["CAL-05"].passed
    assert verdict(list(found.values())) == "NO CERTIFICADO"


def test_certification_detects_documents_missing_from_the_index(monkeypatch):
    original = certification.build_search_index

    def incomplete(*args, **kwargs):
        index = original(*args, **kwargs)
        return DocumentSearchIndex(
            index.documents[1:], config=index.config
        )

    monkeypatch.setattr(certification, "build_search_index", incomplete)

    found = {r.check_id: r for r in run_certification()}

    assert not found["CAL-07"].passed
