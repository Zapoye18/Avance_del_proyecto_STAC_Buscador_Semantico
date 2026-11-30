import re
from pathlib import Path

from app.audit import fingerprint
from app.certification import DEPARTMENTS
from app.classification import MODEL_PATH, MODEL_VERSION
from app.search import SELECTED_CONFIG
from scripts.verify_model_registry import (
    CLASSIFIER_STATUSES,
    load_registry,
    verify,
)

ROOT = Path(__file__).resolve().parents[1]
DOCUMENT = ROOT / "docs" / "model_governance.md"
CERTIFICATION = ROOT / "app" / "certification.py"

REQUIRED_SECTIONS = [
    "Propósito y alcance",
    "Qué es una versión",
    "Estados y ciclo de vida de una versión",
    "Registro de versiones",
    "Control de calidad",
    "Promoción, reversión y retiro",
    "Política de mantenimiento",
    "Seguridad del artefacto",
    "Estado de cumplimiento",
    "Decisiones pendientes de aprobación",
    "Criterios de aceptación y revisión",
]


def text():
    return DOCUMENT.read_text(encoding="utf-8")


def active(versions):
    return [v for v in versions if v["status"] == "active"]


# ---------------------------------------------------------------------------
# Registro contra artefactos y código
# ---------------------------------------------------------------------------

def test_registry_matches_artifacts_datasets_and_metrics():
    assert verify() == []


def test_active_classifier_is_the_one_the_code_uses():
    registry = load_registry()
    (version,) = active(registry["classifier_versions"])

    assert version["name"] == MODEL_VERSION
    assert ROOT / version["artifact"]["path"] == MODEL_PATH


def test_active_search_config_is_the_one_the_code_uses():
    registry = load_registry()
    (version,) = active(registry["search_config_versions"])

    assert version["config"] == SELECTED_CONFIG.to_dict()
    assert version["config_sha256_16"] == fingerprint(version["config"])


def test_every_search_config_fingerprint_matches_the_audit_formula():
    for version in load_registry()["search_config_versions"]:
        assert version["config_sha256_16"] == fingerprint(version["config"])


def test_registry_departments_match_the_catalog():
    registry = load_registry()

    for version in registry["classifier_versions"]:
        assert set(version["dataset"]["documents_per_department"]) == set(
            DEPARTMENTS
        )

    (svm,) = active(registry["classifier_versions"])

    assert set(svm["per_department"]) == set(DEPARTMENTS)


def test_registry_statuses_are_the_documented_ones():
    body = text()

    for status in CLASSIFIER_STATUSES | {"reference"}:
        assert f"`{status}`" in body


# ---------------------------------------------------------------------------
# Documento contra registro
# ---------------------------------------------------------------------------

def test_document_has_every_required_section():
    headings = re.findall(r"^## \d+\. (.+)$", text(), re.MULTILINE)

    assert headings == REQUIRED_SECTIONS


def test_document_lists_every_registered_version():
    registry = load_registry()
    body = text()

    for version in registry["classifier_versions"]:
        assert f"`{version['name']}`" in body
        assert version["artifact"]["sha256"][:12] in body

    for version in registry["search_config_versions"]:
        assert f"`{version['name']}`" in body
        assert version["config_sha256_16"] in body

    dataset = registry["classifier_versions"][0]["dataset"]

    assert dataset["sha256_lf"][:12] in body


def test_document_reports_the_registered_metrics():
    registry = load_registry()
    body = text()

    for version in registry["classifier_versions"]:
        for metric in ("accuracy", "f1_macro"):
            assert f"{version['metrics'][metric]:.4f}" in body


def test_quality_gates_are_all_defined():
    body = text()

    for number in range(1, 13):
        assert f"| Q-{number:02d} |" in body


def test_compliance_table_uses_only_known_statuses():
    section = text().split("## 9. Estado de cumplimiento")[1].split("## 10.")[0]
    statuses = re.findall(
        r"^\| \d+ \| .+? \| (\w+) \|", section, re.MULTILINE
    )

    assert len(statuses) >= 15
    assert set(statuses) <= {"Implementado", "Parcial", "Pendiente"}


def test_pending_decisions_are_listed():
    ids = set(re.findall(r"\*\*(M-\d)\.\*\*", text()))

    assert ids == {"M-1", "M-2", "M-3", "M-4", "M-5", "M-6"}


def test_cited_certification_controls_exist():
    cited = set(re.findall(r"\b(?:CAL|API|IDX|OPS)-\d{2}\b", text()))
    defined = set(
        re.findall(
            r'_check\("([A-Z]+-\d{2})"',
            CERTIFICATION.read_text(encoding="utf-8"),
        )
    )

    assert cited
    assert cited <= defined
