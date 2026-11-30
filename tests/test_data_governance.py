import re
from pathlib import Path

from app.audit import ACTIONS
from app.certification import DEPARTMENTS
from app.database.base import Base
from app.database.models import Document, Validation

ROOT = Path(__file__).resolve().parents[1]
DOCUMENT = ROOT / "docs" / "data_governance.md"
CERTIFICATION = ROOT / "app" / "certification.py"

REQUIRED_SECTIONS = [
    "Propósito y alcance",
    "Principios",
    "Roles y responsabilidades",
    "Inventario de datos y clasificación",
    "Ciclo de vida documental",
    "Validación humana de etiquetas",
    "Publicación e indexación",
    "Calidad de datos y metadatos",
    "Versionado y obsolescencia",
    "Retención y eliminación",
    "Privacidad y confidencialidad",
    "Modelos, índice y evaluación",
    "Auditoría y trazabilidad",
    "Acceso y respaldo",
    "Incidentes y excepciones",
    "Estado de cumplimiento",
    "Decisiones pendientes de aprobación",
    "Mantenimiento y criterios de aceptación",
]


def text():
    return DOCUMENT.read_text(encoding="utf-8")


def check_values(model, constraint_name):
    for constraint in model.__table__.constraints:
        name = getattr(constraint, "name", None) or ""
        if name.endswith(constraint_name):
            return set(re.findall(r"'(\w+)'", str(constraint.sqltext)))
    raise AssertionError(f"No existe la restricción {constraint_name}")


def test_document_has_every_required_section():
    headings = re.findall(r"^## \d+\. (.+)$", text(), re.MULTILINE)

    assert headings == REQUIRED_SECTIONS


def test_document_statuses_match_the_database():
    statuses = check_values(Document, "valid_status")
    documented = set(re.findall(r"^\| `(\w+)` \|", text(), re.MULTILINE))

    assert statuses <= documented


def test_validation_types_match_the_database():
    types = check_values(Validation, "valid_validation_type")
    body = text()

    for validation_type in types:
        assert f"`{validation_type}`" in body


def test_department_catalog_matches_the_code():
    body = text()

    for department in DEPARTMENTS:
        assert f"`{department}`" in body


def test_tables_named_in_the_policy_exist():
    named = set(re.findall(r"`(\w+)`", text())) & {
        "documents", "classifications", "validations", "model_versions",
        "search_queries", "search_results", "audit_events",
    }

    assert named == {
        "documents", "classifications", "validations", "model_versions",
        "search_queries", "search_results", "audit_events",
    }
    assert named <= set(Base.metadata.tables)


def test_cited_certification_controls_exist():
    cited = set(re.findall(r"\b(?:CAL|API|IDX|OPS)-\d{2}\b", text()))
    defined = set(
        re.findall(r'_check\("([A-Z]+-\d{2})"', CERTIFICATION.read_text(encoding="utf-8"))
    )

    assert cited
    assert cited <= defined


def test_compliance_table_uses_only_known_statuses():
    section = text().split("## 16. Estado de cumplimiento")[1].split("## 17.")[0]
    statuses = re.findall(
        r"^\| \d+ \| .+? \| (\w+) \|", section, re.MULTILINE
    )

    assert len(statuses) >= 15
    assert set(statuses) <= {"Implementado", "Parcial", "Pendiente"}


def test_pending_decisions_are_listed():
    ids = set(re.findall(r"\*\*(D-\d)\.\*\*", text()))

    assert ids == {"D-1", "D-2", "D-3", "D-4", "D-5", "D-6"}


def test_audit_actions_in_the_policy_match_the_code():
    section = text().split("## 13. Auditoría y trazabilidad")[1].split("## 14.")[0]
    listed = set(re.findall(r"`([a-z]+\.[a-z_]+)`", section))

    assert listed == set(ACTIONS)
