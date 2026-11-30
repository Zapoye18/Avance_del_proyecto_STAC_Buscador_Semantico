"""
Verifica el registro de versiones de modelo (GOV-03).

Comprueba que lo que dice ``models/classifier/registry.json`` coincide con
lo que hay en disco: hash y tamaño de cada artefacto, hash del dataset de
entrenamiento, métricas guardadas por los scripts de entrenamiento y
configuración vigente del buscador.

Solo usa la biblioteca estándar, de modo que se puede ejecutar antes de
instalar las dependencias del proyecto.

    docker compose run --rm api python -m scripts.verify_model_registry

Termina con código 1 si encuentra diferencias.
"""

import hashlib
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

REGISTRY = ROOT / "models/classifier/registry.json"
SVM_V1_METRICS = ROOT / "models/classifier/svm_v1_metrics.json"
COMPARISON = ROOT / "models/classifier/comparison.json"
SELECTED_CONFIG = (
    ROOT / "data/evaluation/reports/selected_search_config.json"
)

CLASSIFIER_STATUSES = {"experimental", "candidate", "active", "retired"}
SEARCH_STATUSES = {"reference", "candidate", "active", "retired"}

REQUIRED_CLASSIFIER_FIELDS = {
    "name", "status", "algorithm", "pipeline", "preprocessing", "dataset",
    "validation", "metrics", "artifact", "sklearn_version", "trained_at",
    "approved_by",
}
REQUIRED_SEARCH_FIELDS = {
    "name", "status", "config", "config_sha256_16", "source", "metrics",
}
METRIC_NAMES = ("accuracy", "precision_macro", "recall_macro", "f1_macro")

# Las métricas se guardan con 4 decimales en el registro.
METRIC_TOLERANCE = 0.00006


def sha256_file(path):
    """SHA-256 de un archivo binario (artefactos de modelo)."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def sha256_text_file(path):
    """
    SHA-256 de un archivo de texto con los saltos de línea normalizados.

    Evita que el hash cambie por CRLF/LF entre Windows y Linux.
    """
    data = Path(path).read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def config_fingerprint(config):
    """
    Misma fórmula que ``app.audit.fingerprint``. Una prueba
    (tests/test_model_registry.py) comprueba que no se desalineen.
    """
    encoded = json.dumps(config, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:16]


def load_registry(path=REGISTRY):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _check_metrics(version, expected, source, problems):
    name = version["name"]

    for metric in METRIC_NAMES:
        registered = version["metrics"].get(metric)

        if registered is None:
            problems.append(f"{name}: falta la métrica {metric}.")
            continue

        if abs(registered - expected[metric]) > METRIC_TOLERANCE:
            problems.append(
                f"{name}: {metric} registrada ({registered}) no coincide "
                f"con {source} ({expected[metric]:.4f})."
            )


def verify_classifiers(registry, root, problems):
    versions = registry.get("classifier_versions", [])
    names = [version.get("name") for version in versions]

    if len(names) != len(set(names)):
        problems.append("Hay nombres de versión de clasificador repetidos.")

    active = [v for v in versions if v.get("status") == "active"]

    if len(active) != 1:
        problems.append(
            f"Debe haber exactamente 1 clasificador activo; hay {len(active)}."
        )
    elif registry.get("active_classifier") != active[0]["name"]:
        problems.append(
            "active_classifier no coincide con la versión en estado active."
        )

    comparison = _read_json(root / COMPARISON.relative_to(ROOT))
    svm_v1 = _read_json(root / SVM_V1_METRICS.relative_to(ROOT))

    for version in versions:
        name = version.get("name", "(sin nombre)")
        missing = REQUIRED_CLASSIFIER_FIELDS - set(version)

        if missing:
            problems.append(f"{name}: faltan campos {sorted(missing)}.")
            continue

        if version["status"] not in CLASSIFIER_STATUSES:
            problems.append(
                f"{name}: estado desconocido {version['status']!r}."
            )

        # Artefacto: existe, mismo tamaño y mismo hash.
        artifact = version["artifact"]
        artifact_path = root / artifact["path"]

        if not artifact_path.is_file():
            problems.append(f"{name}: no existe {artifact['path']}.")
        else:
            if artifact_path.stat().st_size != artifact["size_bytes"]:
                problems.append(f"{name}: el tamaño del artefacto cambió.")

            if sha256_file(artifact_path) != artifact["sha256"]:
                problems.append(
                    f"{name}: el SHA-256 de {artifact['path']} no coincide "
                    "con el registro."
                )

        # Dataset de entrenamiento.
        dataset = version["dataset"]
        dataset_path = root / dataset["file"]

        if not dataset_path.is_file():
            problems.append(f"{name}: no existe {dataset['file']}.")
        elif sha256_text_file(dataset_path) != dataset["sha256_lf"]:
            problems.append(
                f"{name}: {dataset['file']} cambió desde que se entrenó "
                "la versión. Si el corpus cambió, evalúe un reentrenamiento "
                "(docs/model_governance.md, sección 7)."
            )

        # Métricas contra el archivo que escribió el entrenamiento.
        if name == "svm_v1":
            _check_metrics(version, svm_v1["metrics"], "svm_v1_metrics.json", problems)
        elif name in comparison.get("results", {}):
            _check_metrics(
                version, comparison["results"][name], "comparison.json", problems
            )


def verify_search_configs(registry, root, problems):
    versions = registry.get("search_config_versions", [])
    active = [v for v in versions if v.get("status") == "active"]

    if len(active) != 1:
        problems.append(
            "Debe haber exactamente 1 configuración de búsqueda activa; "
            f"hay {len(active)}."
        )
    elif registry.get("active_search_config") != active[0]["name"]:
        problems.append(
            "active_search_config no coincide con la versión en estado active."
        )

    selected = _read_json(root / SELECTED_CONFIG.relative_to(ROOT))["config"]

    for version in versions:
        name = version.get("name", "(sin nombre)")
        missing = REQUIRED_SEARCH_FIELDS - set(version)

        if missing:
            problems.append(f"{name}: faltan campos {sorted(missing)}.")
            continue

        if version["status"] not in SEARCH_STATUSES:
            problems.append(
                f"{name}: estado desconocido {version['status']!r}."
            )

        if config_fingerprint(version["config"]) != version["config_sha256_16"]:
            problems.append(
                f"{name}: config_sha256_16 no corresponde a su configuración."
            )

        if version["status"] == "active" and version["config"] != selected:
            problems.append(
                f"{name}: la configuración activa no coincide con "
                "selected_search_config.json."
            )


def verify(registry_path=REGISTRY, root=ROOT):
    """Devuelve la lista de diferencias; vacía si todo coincide."""
    problems = []
    registry_path = Path(registry_path)

    if not registry_path.is_file():
        return [f"No existe el registro: {registry_path}."]

    registry = load_registry(registry_path)

    if registry.get("schema_version") != 1:
        problems.append("schema_version no soportada.")

    verify_classifiers(registry, Path(root), problems)
    verify_search_configs(registry, Path(root), problems)

    return problems


def main():
    registry = load_registry()

    print("=== VERSIONES DE CLASIFICADOR ===")

    for version in registry["classifier_versions"]:
        print(
            f"{version['name']:<12} {version['status']:<13} "
            f"f1_macro={version['metrics']['f1_macro']:.4f}  "
            f"sha256={version['artifact']['sha256'][:12]}"
        )

    print("\n=== CONFIGURACIONES DE BÚSQUEDA ===")

    for version in registry["search_config_versions"]:
        print(
            f"{version['name']:<16} {version['status']:<10} "
            f"ndcg@5={version['metrics']['ndcg@5']:.4f}  "
            f"huella={version['config_sha256_16']}"
        )

    problems = verify()

    print("\n=== VERIFICACIÓN ===")

    if problems:
        for problem in problems:
            print(f"- {problem}")

        print(f"\n{len(problems)} diferencia(s). Revise el registro.")
        return 1

    print("El registro coincide con los artefactos, el dataset y las métricas.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
