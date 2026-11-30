"""
Evalúa el buscador contra data/evaluation y genera el reporte base.

Uso:
    python -m scripts.evaluate
    python -m scripts.evaluate --config selected
    python -m scripts.evaluate --name tfidf_baseline --ks 1 3 5 10

Archivos generados en data/evaluation/reports/:
    <name>.md            reporte legible
    <name>.json          métricas completas (ambos umbrales de relevancia)
    <name>_queries.csv   métricas por consulta (umbral relevance >= 1)
"""

import argparse
import csv
import json
from pathlib import Path

from app.evaluation import (
    DEFAULT_KS,
    EVALUATION_DIR,
    evaluate,
    load_queries,
    load_relevance,
)
from app.search import (
    BASELINE_CONFIG,
    SELECTED_CONFIG,
    build_search_index,
)


REPORTS_DIR = EVALUATION_DIR / "reports"

CATEGORY_LABELS = {
    "palabra_clave": "palabra clave",
    "lenguaje_natural": "lenguaje natural",
    "parafrasis_sinonimo": "paráfrasis/sinónimo",
    "multi_documento": "multi documento",
}


def pct(value):
    return f"{value:.3f}"


def summary_table(evaluation, ks):
    summary = evaluation.summary()
    lines = [
        "| k | Precision | Recall | HitRate | MAP | nDCG |",
        "|---|---|---|---|---|---|",
    ]
    for k in ks:
        lines.append(
            f"| {k} "
            f"| {pct(summary[f'precision@{k}'])} "
            f"| {pct(summary[f'recall@{k}'])} "
            f"| {pct(summary[f'hit_rate@{k}'])} "
            f"| {pct(summary[f'map@{k}'])} "
            f"| {pct(summary[f'ndcg@{k}'])} |"
        )
    return "\n".join(lines)


def category_table(evaluation, k):
    lines = [
        f"| Categoría | Consultas | MRR | Recall@{k} | HitRate@{k} | nDCG@{k} |",
        "|---|---|---|---|---|---|",
    ]
    for category in evaluation.categories():
        count = sum(
            1 for r in evaluation.per_query if r.category == category
        )
        s = evaluation.summary(category)
        label = CATEGORY_LABELS.get(category, category)
        lines.append(
            f"| {label} | {count} | {pct(s['mrr'])} "
            f"| {pct(s[f'recall@{k}'])} "
            f"| {pct(s[f'hit_rate@{k}'])} "
            f"| {pct(s[f'ndcg@{k}'])} |"
        )
    return "\n".join(lines)


def build_markdown(name, lenient, strict, ks, num_documents):
    k_main = 5 if 5 in ks else ks[-1]
    k_max = max(ks)
    total = len(lenient.per_query) + len(lenient.no_answer)
    overall = lenient.summary()

    lines = [
        f"# Reporte de evaluación: {name}",
        "",
        f"- Documentos indexados: {num_documents}",
        f"- Consultas: {total} "
        f"({len(lenient.per_query)} con respuesta, "
        f"{len(lenient.no_answer)} sin respuesta)",
        f"- Cortes evaluados: k = {', '.join(map(str, ks))}",
        "- Promedio macro: cada consulta pesa igual.",
        "- nDCG usa siempre los grados completos (1 y 2), por eso es "
        "igual en ambos umbrales.",
        "",
        "## Resultados globales (relevante = relevancia ≥ 1)",
        "",
        f"**MRR: {pct(overall['mrr'])}**",
        "",
        summary_table(lenient, ks),
        "",
        "## Resultados estrictos (relevante = relevancia 2)",
        "",
        f"**MRR: {pct(strict.summary()['mrr'])}**",
        "",
        summary_table(strict, ks),
        "",
        f"## Por categoría (k = {k_main}, relevancia ≥ 1)",
        "",
        category_table(lenient, k_main),
        "",
        "## Consultas sin respuesta",
        "",
    ]

    fp = lenient.false_positive_rate()
    if fp is None:
        lines.append("No hay consultas sin respuesta.")
    else:
        lines.append(
            f"Tasa de falsos positivos: **{fp:.0%}** "
            f"(consultas fuera de dominio que aun así devuelven resultados; "
            f"lo ideal es 0 %)."
        )
        lines.append("")
        lines.append("| Consulta | Resultados devueltos |")
        lines.append("|---|---|")
        for r in lenient.no_answer:
            lines.append(f"| {r.query} | {len(r.ranking)} |")

    failures = lenient.failures(k_max)
    lines += [
        "",
        f"## Consultas fallidas (ningún relevante en el top {k_max})",
        "",
    ]
    if not failures:
        lines.append("Ninguna.")
    else:
        lines.append("| ID | Consulta | Categoría | Top 3 devuelto |")
        lines.append("|---|---|---|---|")
        for r in failures:
            top = ", ".join(r.ranking[:3]) or "(sin resultados)"
            lines.append(
                f"| {r.query_id} | {r.query} | {r.category} | {top} |"
            )

    worst = sorted(
        lenient.per_query,
        key=lambda r: r.metrics[f"ndcg@{k_main}"],
    )[:5]
    lines += [
        "",
        f"## 5 consultas con menor nDCG@{k_main}",
        "",
        "| ID | Consulta | nDCG | RR |",
        "|---|---|---|---|",
    ]
    for r in worst:
        lines.append(
            f"| {r.query_id} | {r.query} "
            f"| {pct(r.metrics[f'ndcg@{k_main}'])} "
            f"| {pct(r.metrics['mrr'])} |"
        )

    lines.append("")
    return "\n".join(lines)


def to_json(evaluation):
    return {
        "min_relevance": evaluation.min_relevance,
        "ks": list(evaluation.ks),
        "overall": evaluation.summary(),
        "by_category": {
            c: evaluation.summary(c) for c in evaluation.categories()
        },
        "false_positive_rate": evaluation.false_positive_rate(),
        "queries": [
            {
                "query_id": r.query_id,
                "query": r.query,
                "category": r.category,
                "num_relevant": r.num_relevant,
                "ranking": r.ranking,
                "metrics": r.metrics,
            }
            for r in evaluation.per_query
        ],
        "no_answer_queries": [
            {
                "query_id": r.query_id,
                "query": r.query,
                "ranking": r.ranking,
            }
            for r in evaluation.no_answer
        ],
    }


def write_query_csv(evaluation, path):
    metric_names = list(evaluation.per_query[0].metrics)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(
            ["query_id", "category", "num_relevant", *metric_names, "top_results"]
        )
        for r in evaluation.per_query:
            writer.writerow([
                r.query_id,
                r.category,
                r.num_relevant,
                *[round(r.metrics[m], 4) for m in metric_names],
                " | ".join(r.ranking[:5]),
            ])


def main():
    parser = argparse.ArgumentParser(
        description="Evaluación de recuperación del buscador"
    )
    parser.add_argument(
        "--config",
        choices=["baseline", "selected"],
        default="baseline",
        help="Configuración del buscador a evaluar.",
    )
    parser.add_argument(
        "--name",
        default=None,
        help="Prefijo de los reportes (por defecto tfidf_<config>).",
    )
    parser.add_argument(
        "--ks",
        type=int,
        nargs="+",
        default=list(DEFAULT_KS),
        help="Cortes k a evaluar.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=REPORTS_DIR,
        help="Carpeta donde se guardan los reportes.",
    )
    args = parser.parse_args()

    queries = load_queries()
    relevance = load_relevance()
    config = {
        "baseline": BASELINE_CONFIG,
        "selected": SELECTED_CONFIG,
    }[args.config]
    name = args.name or f"tfidf_{args.config}"

    index = build_search_index(config=config)

    lenient = evaluate(
        index.search, queries, relevance, ks=args.ks, min_relevance=1
    )
    strict = evaluate(
        index.search, queries, relevance, ks=args.ks, min_relevance=2
    )

    args.output_dir.mkdir(parents=True, exist_ok=True)
    ks = list(lenient.ks)

    markdown = build_markdown(
        name, lenient, strict, ks, len(index.documents)
    )
    (args.output_dir / f"{name}.md").write_text(
        markdown, encoding="utf-8"
    )

    payload = {
        "system": name,
        "num_documents": len(index.documents),
        "relevance_ge_1": to_json(lenient),
        "relevance_eq_2": to_json(strict),
    }
    (args.output_dir / f"{name}.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    write_query_csv(lenient, args.output_dir / f"{name}_queries.csv")

    print(markdown)
    print(f"Reportes guardados en {args.output_dir}")


if __name__ == "__main__":
    main()
