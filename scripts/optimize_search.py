"""
Experimentos de optimización del buscador (EVA-03).

Uso:
    python -m scripts.optimize_search

Genera en data/evaluation/reports/:
    optimization_report.md      reporte comparativo
    optimization_results.csv    métricas de todas las configuraciones
    selected_search_config.json configuración seleccionada y su evidencia
"""

import argparse
import csv
import json
from dataclasses import replace
from pathlib import Path

from app.evaluation import (
    EVALUATION_DIR,
    load_queries,
    load_relevance,
)
from app.optimization import (
    KS,
    PRIMARY_METRIC,
    TOLERANCE,
    ablation,
    complexity,
    config_grid,
    cross_validate_selection,
    describe_config,
    one_factor_experiments,
    paired_bootstrap,
    paired_deltas,
    run_config,
    select_config,
    select_threshold,
    split_folds,
    threshold_analysis,
    top_scores,
    win_loss_tie,
)
from app.search import BASELINE_CONFIG, build_search_index


REPORTS_DIR = EVALUATION_DIR / "reports"

COMPONENT_LABELS = {
    "remove_stopwords": "Quitar stopwords",
    "stemming": "Stemming en español",
    "title_weight": "Título x2",
    "sublinear_tf": "TF sublineal",
    "max_df": "max_df",
    "ngram_range": "N-gramas",
    "ranking": "Ranking BM25",
}

CATEGORY_LABELS = {
    "palabra_clave": "palabra clave",
    "lenguaje_natural": "lenguaje natural",
    "parafrasis_sinonimo": "paráfrasis/sinónimo",
    "multi_documento": "multi documento",
}


def f3(value):
    return f"{value:.3f}"


def signed(value):
    return f"{value:+.3f}"


def interval(low, high):
    return f"[{low:+.3f}, {high:+.3f}]"


def comparison_row(label, result, baseline):
    deltas = paired_deltas(result, baseline)
    mean, low, high = paired_bootstrap(deltas)
    wins, losses, ties = win_loss_tie(deltas)
    s = result.summary()

    return (
        f"| {label} | {f3(s['mrr'])} | {f3(s['ndcg@5'])} "
        f"| {f3(s['recall@5'])} | {signed(mean)} "
        f"| {interval(low, high)} | {wins} / {losses} / {ties} |"
    )


COMPARISON_HEADER = (
    "| Configuración | MRR | nDCG@5 | Recall@5 | Δ nDCG@5 | IC 95 % "
    "| Mejora / empeora / igual |\n"
    "|---|---|---|---|---|---|---|"
)


def metric_table(baseline, selected):
    lines = [
        "| Métrica | Línea base | Seleccionada | Δ |",
        "|---|---|---|---|",
    ]
    b, s = baseline.summary(), selected.summary()

    names = [("MRR", "mrr")]
    for k in KS:
        names += [
            (f"Precision@{k}", f"precision@{k}"),
            (f"Recall@{k}", f"recall@{k}"),
            (f"HitRate@{k}", f"hit_rate@{k}"),
            (f"MAP@{k}", f"map@{k}"),
            (f"nDCG@{k}", f"ndcg@{k}"),
        ]

    for label, key in names:
        lines.append(
            f"| {label} | {f3(b[key])} | {f3(s[key])} "
            f"| {signed(s[key] - b[key])} |"
        )

    fp_b = baseline.evaluation.false_positive_rate()
    fp_s = selected.evaluation.false_positive_rate()
    lines.append(
        f"| Falsos positivos (sin respuesta) | {fp_b:.0%} | {fp_s:.0%} | |"
    )

    return "\n".join(lines)


def category_table(baseline, selected):
    lines = [
        "| Categoría | Consultas | nDCG@5 base | nDCG@5 selec. | Δ "
        "| MRR base | MRR selec. |",
        "|---|---|---|---|---|---|---|",
    ]

    for category in baseline.evaluation.categories():
        count = sum(
            1 for r in baseline.evaluation.per_query
            if r.category == category
        )
        b = baseline.summary(category)
        s = selected.summary(category)
        label = CATEGORY_LABELS.get(category, category)

        lines.append(
            f"| {label} | {count} | {f3(b['ndcg@5'])} "
            f"| {f3(s['ndcg@5'])} | {signed(s['ndcg@5'] - b['ndcg@5'])} "
            f"| {f3(b['mrr'])} | {f3(s['mrr'])} |"
        )

    return "\n".join(lines)


def query_changes(baseline, selected, queries):
    text = {q.query_id: q.query for q in queries}
    base = baseline.per_query()
    cand = selected.per_query()

    changes = sorted(
        ((cand[q] - base[q], q) for q in base if abs(cand[q] - base[q]) > 1e-9),
        reverse=True,
    )

    lines = [
        "| ID | Consulta | nDCG@5 base | nDCG@5 selec. | Δ |",
        "|---|---|---|---|---|",
    ]
    for delta, q in changes:
        lines.append(
            f"| {q} | {text[q]} | {f3(base[q])} | {f3(cand[q])} "
            f"| {signed(delta)} |"
        )

    return "\n".join(lines)


def write_results_csv(results, path):
    ordered = sorted(
        results,
        key=lambda r: (-r.mean(PRIMARY_METRIC), complexity(r.config)),
    )

    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            "rank", "name", "changes", "ranking", "ngram_range",
            "remove_stopwords", "stemming", "sublinear_tf", "title_weight",
            "max_df", "bm25_k1", "bm25_b", "mrr", "ndcg@1", "ndcg@3",
            "ndcg@5", "ndcg@10", "recall@5", "precision@5", "map@5",
        ])
        for position, r in enumerate(ordered, start=1):
            c, s = r.config, r.summary()
            writer.writerow([
                position, r.name, complexity(c), c.ranking,
                f"{c.ngram_range[0]}-{c.ngram_range[1]}",
                c.remove_stopwords, c.stemming, c.sublinear_tf,
                c.title_weight, c.max_df,
                c.bm25_k1 if c.ranking == "bm25" else "",
                c.bm25_b if c.ranking == "bm25" else "",
                round(s["mrr"], 4), round(s["ndcg@1"], 4),
                round(s["ndcg@3"], 4), round(s["ndcg@5"], 4),
                round(s["ndcg@10"], 4), round(s["recall@5"], 4),
                round(s["precision@5"], 4), round(s["map@5"], 4),
            ])


def main():
    parser = argparse.ArgumentParser(
        description="Experimentos de optimización del buscador"
    )
    parser.add_argument("--output-dir", type=Path, default=REPORTS_DIR)
    args = parser.parse_args()

    queries = load_queries()
    relevance = load_relevance()
    documents = build_search_index(config=BASELINE_CONFIG).documents

    baseline = run_config(
        documents, BASELINE_CONFIG, queries, relevance, "línea base"
    )
    answerable = {r.query_id for r in baseline.evaluation.per_query}
    no_answer = len(baseline.evaluation.no_answer)

    # 1. Un factor a la vez
    single = [
        (label, run_config(documents, config, queries, relevance, label))
        for label, config in one_factor_experiments()
    ]

    # 2. Cuadrícula completa
    grid = [
        run_config(documents, config, queries, relevance)
        for config in config_grid()
    ]
    tfidf_grid = [r for r in grid if r.config.ranking == "tfidf"]
    bm25_grid = [r for r in grid if r.config.ranking == "bm25"]

    # 3. Selección y validación
    chosen = select_config(grid)
    best_raw = max(grid, key=lambda r: r.mean(PRIMARY_METRIC))
    folds = split_folds(queries, answerable)
    cv_rows = cross_validate_selection(grid, baseline, folds)
    ablation_rows = ablation(
        documents, chosen.config, queries, relevance, chosen
    )

    # 4. Umbral de score
    thresholds = threshold_analysis(documents, chosen.config, queries, relevance)
    picked = select_threshold(thresholds)
    answerable_scores, no_answer_scores = top_scores(
        documents, chosen.config, queries, relevance
    )

    final_config = replace(chosen.config, min_score=picked["threshold"])
    final = run_config(
        documents, final_config, queries, relevance, "configuración seleccionada"
    )

    deltas = paired_deltas(final, baseline)
    mean, low, high = paired_bootstrap(deltas)
    wins, losses, ties = win_loss_tie(deltas)

    # ------------------------------------------------------------------
    # Reporte
    # ------------------------------------------------------------------
    lines = [
        "# Reporte de optimización del buscador (EVA-03)",
        "",
        "## Resumen",
        "",
        f"- Línea base: TF-IDF con coseno, n-gramas (1, 2), sin limpieza "
        f"adicional.",
        f"- **Configuración seleccionada: {describe_config(final_config)}.**",
        f"- nDCG@5: {f3(baseline.mean())} → **{f3(final.mean())}** "
        f"({signed(mean)}, IC 95 % {interval(low, high)}).",
        f"- MRR: {f3(baseline.mean('mrr'))} → **{f3(final.mean('mrr'))}**.",
        f"- Consultas con respuesta ({len(answerable)}): "
        f"mejoran {wins}, empeoran {losses}, sin cambio {ties}.",
        f"- Falsos positivos en consultas sin respuesta "
        f"({no_answer}): {baseline.evaluation.false_positive_rate():.0%} → "
        f"{final.evaluation.false_positive_rate():.0%}.",
        "",
        "## Método",
        "",
        f"- Datos: {len(answerable)} consultas con respuesta y {no_answer} "
        f"sin respuesta (EVA-01); {len(documents)} documentos.",
        f"- Métrica principal: **nDCG@5**, declarada antes de correr los "
        f"experimentos. MRR como métrica secundaria.",
        f"- {len(grid)} configuraciones comparadas "
        f"({len(tfidf_grid)} TF-IDF y {len(bm25_grid)} BM25).",
        f"- Regla de selección: entre las configuraciones a menos de "
        f"{TOLERANCE} de nDCG@5 del mejor resultado se elige la que "
        f"cambia menos parámetros respecto a la línea base; el desempate "
        f"es MRR.",
        "- Cada configuración se compara con la línea base consulta por "
        "consulta con bootstrap pareado (5 000 remuestreos, semilla 0). "
        "Un intervalo que incluye 0 indica que la mejora podría ser ruido.",
        "",
        "## Resultados de la configuración seleccionada",
        "",
        metric_table(baseline, final),
        "",
        "### Por categoría",
        "",
        category_table(baseline, final),
        "",
        "### Consultas que cambian",
        "",
        query_changes(baseline, final, queries),
        "",
        "## Experimentos de un solo factor",
        "",
        "Cada fila cambia un parámetro respecto a la línea base.",
        "",
        COMPARISON_HEADER,
        comparison_row("Línea base", baseline, baseline),
    ]

    for label, result in single:
        lines.append(comparison_row(label, result, baseline))

    lines += [
        "",
        "## Mejores combinaciones",
        "",
        "### Top 10 por nDCG@5 (toda la cuadrícula)",
        "",
        COMPARISON_HEADER,
    ]

    ordered = sorted(
        grid,
        key=lambda r: (-r.mean(PRIMARY_METRIC), complexity(r.config)),
    )
    for result in ordered[:10]:
        lines.append(comparison_row(result.name, result, baseline))

    best_bm25 = max(bm25_grid, key=lambda r: r.mean(PRIMARY_METRIC))
    best_tfidf = max(tfidf_grid, key=lambda r: r.mean(PRIMARY_METRIC))

    lines += [
        "",
        "### Mejor TF-IDF contra mejor BM25",
        "",
        COMPARISON_HEADER,
        comparison_row("TF-IDF: " + best_tfidf.name, best_tfidf, baseline),
        comparison_row("BM25: " + best_bm25.name, best_bm25, baseline),
        "",
        "## Qué aporta cada componente (ablación)",
        "",
        "Se quita un componente a la vez de la configuración seleccionada. "
        "Δ positivo = el componente ayuda.",
        "",
        "| Componente | nDCG@5 sin él | Δ al incluirlo | IC 95 % "
        "| Mejora / empeora / igual |",
        "|---|---|---|---|---|",
    ]

    for row in ablation_rows:
        w, l, t = row["wins_losses_ties"]
        lines.append(
            f"| {COMPONENT_LABELS.get(row['component'], row['component'])} "
            f"| {f3(row['without'].mean())} "
            f"| {signed(row['delta'])} "
            f"| {interval(row['ci_low'], row['ci_high'])} "
            f"| {w} / {l} / {t} |"
        )

    solid = [
        COMPONENT_LABELS.get(r["component"], r["component"])
        for r in ablation_rows if r["ci_low"] > 0
    ]
    weak = [
        COMPONENT_LABELS.get(r["component"], r["component"])
        for r in ablation_rows if r["ci_low"] <= 0
    ]
    lines += [
        "",
        "Evidencia sólida (el IC 95 % no incluye 0): "
        + (", ".join(solid) if solid else "ninguno") + ".",
        "Evidencia débil (el IC incluye 0; el aporte podría ser ruido): "
        + (", ".join(weak) if weak else "ninguno") + ".",
    ]

    lines += [
        "",
        "## Validación de la selección",
        "",
        "Las consultas se dividen en dos mitades balanceadas por categoría. "
        "Se elige la configuración con una mitad y se mide la mejora en la "
        "otra, que no intervino en la elección.",
        "",
        "| Mitad de prueba | Configuración elegida con la otra mitad "
        "| nDCG@5 línea base | nDCG@5 elegida | Δ |",
        "|---|---|---|---|---|",
    ]
    for row in cv_rows:
        lines.append(
            f"| {row['fold']} ({row['test_size']} consultas) "
            f"| {row['chosen'].name} | {f3(row['baseline_test_ndcg'])} "
            f"| {f3(row['test_ndcg'])} | {signed(row['test_delta'])} |"
        )

    lines += [
        "",
        f"Mejora media en datos no vistos: "
        f"**{signed(sum(r['test_delta'] for r in cv_rows) / len(cv_rows))}** "
        f"nDCG@5.",
        "",
        "## Umbral de score y consultas sin respuesta",
        "",
        "Se prueba descartar resultados con score bajo para que las "
        "consultas fuera de dominio no devuelvan nada.",
        "",
        "| Umbral | nDCG@5 | Recall@5 | MRR | Falsos positivos "
        "| Consultas con respuesta que quedan vacías |",
        "|---|---|---|---|---|---|",
    ]
    for row in thresholds:
        lines.append(
            f"| {row['threshold']} | {f3(row['ndcg@5'])} "
            f"| {f3(row['recall@5'])} | {f3(row['mrr'])} "
            f"| {row['false_positive_rate']:.0%} "
            f"| {row['answerable_without_results']} |"
        )

    answer_values = sorted(s for _, s in answerable_scores)
    lines += [
        "",
        f"Mejor score por consulta: las consultas con respuesta van de "
        f"{answer_values[0]:.3f} a {answer_values[-1]:.3f} (mediana "
        f"{answer_values[len(answer_values) // 2]:.3f}); las "
        f"{len(no_answer_scores)} sin respuesta van de "
        f"{min(s for _, s in no_answer_scores):.3f} a "
        f"{max(s for _, s in no_answer_scores):.3f}. Los rangos se "
        f"traslapan.",
        "",
        (
            f"**Umbral adoptado: {picked['threshold']}.**"
            if picked["threshold"] > 0 else
            "**No se adopta ningún umbral:** ninguno reduce los falsos "
            "positivos sin degradar la búsqueda."
        ),
        "",
        "## Limitaciones",
        "",
        f"- {len(answerable)} consultas con respuesta es una muestra "
        "pequeña; diferencias de unas milésimas de nDCG@5 no son "
        "concluyentes.",
        "- Las consultas y los juicios de relevancia los redactó una sola "
        "persona (EVA-01) y no se afinaron en función del buscador.",
        "- La cuadrícula es amplia respecto al tamaño del conjunto de "
        "evaluación, por lo que la mejora de la configuración elegida "
        "tiende a estar algo inflada; la validación por mitades es la "
        "estimación más honesta.",
        "- Ninguna configuración léxica resuelve la brecha de vocabulario "
        "(consultas de paráfrasis/sinónimo): requiere búsqueda semántica.",
        "",
    ]

    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "optimization_report.md").write_text(
        "\n".join(lines), encoding="utf-8"
    )
    write_results_csv(grid, args.output_dir / "optimization_results.csv")

    payload = {
        "config": final_config.to_dict(),
        "description": describe_config(final_config),
        "primary_metric": PRIMARY_METRIC,
        "selection_rule": (
            f"Configuración con menos cambios respecto a la línea base "
            f"entre las que quedan a menos de {TOLERANCE} del mejor nDCG@5."
        ),
        "baseline": {k: round(v, 4) for k, v in baseline.summary().items()},
        "selected": {k: round(v, 4) for k, v in final.summary().items()},
        "ndcg5_delta": {
            "mean": round(mean, 4),
            "ci95": [round(low, 4), round(high, 4)],
        },
        "cross_validation_mean_delta": round(
            sum(r["test_delta"] for r in cv_rows) / len(cv_rows), 4
        ),
    }
    (args.output_dir / "selected_search_config.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    print("\n".join(lines))
    print(f"Reportes guardados en {args.output_dir}")


if __name__ == "__main__":
    main()
