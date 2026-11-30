"""
Certificación funcional del sistema de búsqueda (EVA-04).

Uso:
    python -m scripts.certify_search

Ejecuta los controles de app/certification.py y genera en
data/evaluation/reports/:
    search_certification.md    dictamen y reporte legible
    search_certification.json  resultados de todos los controles

Termina con código 1 si el dictamen es NO CERTIFICADO.
"""

import argparse
import hashlib
import json
import platform
import sys
from pathlib import Path

import sklearn

from app.certification import CRITERIA, run_certification, verdict
from app.evaluation import EVALUATION_DIR, QUERIES_FILE, RELEVANCE_FILE
from app.search import SELECTED_CONFIG

REPORTS_DIR = EVALUATION_DIR / "reports"

SUGGESTED_FIXES = {
    "OPS-01": (
        "Agregar al README, antes de `docker compose up api`, el paso "
        "`docker compose run --rm api alembic upgrade head` (comprobado: "
        "crea las 9 tablas). Alternativa: que `load_registered_uploads` "
        "capture `sqlalchemy.exc.OperationalError` y devuelva `[]`, para "
        "que el corpus siga siendo buscable aunque la base no esté migrada."
    ),
    "API-07": (
        "En `app/search_api.py`, capturar el `ValueError` de "
        "`index.search` y responder `HTTPException(status_code=422)`, o "
        "validar `query.strip()` en `SearchRequest`."
    ),
    "IDX-07": (
        "En `load_registered_uploads` excluir también el estado "
        "`rejected`: `Document.document_status.notin_((\"archived\", "
        "\"rejected\"))`."
    ),
    "IDX-08": (
        "Confirmar dónde está implementado el flujo de validación humana "
        "de DAT-04: en el código recibido no hay ruta ni función que "
        "registre validaciones `confirmed`/`corrected` ni que cambie "
        "`document_status`."
    ),
    "OPS-02": (
        "Restaurar `@app.get(\"/documents\")` sobre `get_documents` en "
        "`app/main.py`, o actualizar el README."
    ),
    "CAL-09": (
        "No se corrige con ajustes léxicos (EVA-03). Evaluar búsqueda "
        "semántica con embeddings y un umbral calibrado."
    ),
    "CAL-10": (
        "Igual que CAL-09: la brecha de vocabulario requiere búsqueda "
        "semántica."
    ),
    "CAL-11": (
        "Ajustar el `token_pattern` de `SpanishAnalyzer` para conservar "
        "tokens de un carácter o números como «1.4», y volver a correr "
        "EVA-03 para medir el efecto."
    ),
}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:12]


def cell(text):
    return str(text).replace("|", "\\|").replace("\n", " ")


def build_markdown(results):
    outcome = verdict(results)
    total = len(results)
    passed = sum(r.passed for r in results)
    blocking = [r for r in results if r.blocking]
    blocking_failed = [r for r in blocking if not r.passed]
    open_findings = [r for r in results if not r.passed]

    lines = [
        "# Certificación funcional del sistema de búsqueda (EVA-04)",
        "",
        f"## Dictamen: {outcome}",
        "",
        f"- Controles superados: **{passed} de {total}**.",
        f"- Controles bloqueantes superados: "
        f"**{len(blocking) - len(blocking_failed)} de {len(blocking)}**.",
        f"- Hallazgos abiertos: **{len(open_findings)}** "
        f"({len(blocking_failed)} bloqueantes).",
        "",
    ]

    if outcome == "NO CERTIFICADO":
        ids = ", ".join(r.check_id for r in blocking_failed)
        lines += [
            f"No se certifica mientras haya controles bloqueantes sin "
            f"superar ({ids}). Al corregirlos y volver a ejecutar "
            f"`python -m scripts.certify_search`, el dictamen se "
            f"recalcula solo.",
            "",
        ]
    elif outcome == "CERTIFICADO CON OBSERVACIONES":
        lines += [
            "Todos los controles bloqueantes se superan. Los hallazgos "
            "restantes no impiden la certificación y se listan abajo.",
            "",
        ]

    lines += [
        "## Qué se certificó",
        "",
        "El sistema de búsqueda tal como lo usa la API: `POST /search` "
        "sobre el índice de `get_search_index` (corpus original más "
        "documentos registrados con clasificación guardada) con la "
        "configuración final de EVA-03.",
        "",
        f"- Configuración: {json.dumps(SELECTED_CONFIG.to_dict(), ensure_ascii=False)}",
        f"- Conjunto de evaluación: `search_queries.csv` "
        f"({sha(QUERIES_FILE)}) y `search_relevance.csv` "
        f"({sha(RELEVANCE_FILE)}).",
        f"- Entorno: Python {platform.python_version()}, "
        f"scikit-learn {sklearn.__version__}.",
        "- Las pruebas con base de datos usan SQLite y una carpeta de "
        "documentos temporales y el clasificador SVM real; no tocan los "
        "datos reales.",
        "",
        "## Criterios",
        "",
        "Los criterios de aceptación de la tarea estaban vacíos, por lo "
        "que los umbrales son una **propuesta**; se ajustan en `CRITERIA` "
        "(`app/certification.py`).",
        "",
        "- **Bloqueante:** si falla, el sistema no se certifica.",
        "- **No bloqueante:** si falla, se certifica con observaciones.",
        "",
        "| Parámetro | Valor |",
        "|---|---|",
    ]

    for key, value in CRITERIA.items():
        lines.append(f"| `{key}` | {value} |")

    areas = []
    for r in results:
        if r.area not in areas:
            areas.append(r.area)

    for area in areas:
        lines += [
            "",
            f"## {area}",
            "",
            "| ID | Control | Criterio | Resultado | Estado | Gravedad |",
            "|---|---|---|---|---|---|",
        ]
        for r in (x for x in results if x.area == area):
            lines.append(
                f"| {r.check_id} | {cell(r.title)} | {cell(r.criterion)} "
                f"| {cell(r.measured)} "
                f"| {'✅ Cumple' if r.passed else '❌ No cumple'} "
                f"| {'Bloqueante' if r.blocking else 'No bloqueante'} |"
            )

    lines += ["", "## Hallazgos abiertos", ""]

    if not open_findings:
        lines.append("Ninguno.")
    else:
        ordered = sorted(
            open_findings, key=lambda r: (not r.blocking, r.check_id)
        )
        for r in ordered:
            lines += [
                f"### {r.check_id}: {r.title} "
                f"({'bloqueante' if r.blocking else 'no bloqueante'})",
                "",
                f"- **Qué ocurre:** {r.measured}.",
            ]
            if r.note:
                lines.append(f"- **Detalle:** {r.note}")
            fix = SUGGESTED_FIXES.get(r.check_id)
            if fix:
                lines.append(f"- **Corrección sugerida:** {fix}")
            lines.append("")

    lines += [
        "## Alcance y límites de esta certificación",
        "",
        "- No se probó Docker ni `docker compose`; todo corrió con Python "
        "directamente. Las migraciones de Alembic se verificaron aparte; "
        "las pruebas usan el esquema de los modelos (`create_all`).",
        "- No cubre la interfaz Streamlit, concurrencia ni carga, "
        "autenticación o seguridad, ni corpus de mayor tamaño.",
        "- La calidad se mide con "
        "40 consultas con respuesta redactadas por una sola persona (EVA-01); "
        "los intervalos de confianza son amplios.",
        "- Las latencias se midieron en este entorno y varían entre "
        "corridas y equipos.",
        "- Los resultados de DAT-04 reflejan el código recibido; si la "
        "validación humana está en otra rama, esos controles deben "
        "volver a ejecutarse.",
        "",
        "## Cómo reproducir",
        "",
        "```powershell",
        "docker compose run --rm api python -m scripts.certify_search",
        "docker compose run --rm api python -m pytest tests/test_search_certification.py",
        "```",
        "",
    ]

    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(
        description="Certificación funcional del buscador"
    )
    parser.add_argument("--output-dir", type=Path, default=REPORTS_DIR)
    args = parser.parse_args()

    results = run_certification()
    outcome = verdict(results)

    args.output_dir.mkdir(parents=True, exist_ok=True)

    markdown = build_markdown(results)
    (args.output_dir / "search_certification.md").write_text(
        markdown, encoding="utf-8"
    )

    payload = {
        "verdict": outcome,
        "config": SELECTED_CONFIG.to_dict(),
        "criteria": CRITERIA,
        "checks": [r.to_dict() for r in results],
    }
    (args.output_dir / "search_certification.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    print(markdown)
    print(f"Reportes guardados en {args.output_dir}")

    sys.exit(1 if outcome == "NO CERTIFICADO" else 0)


if __name__ == "__main__":
    main()
