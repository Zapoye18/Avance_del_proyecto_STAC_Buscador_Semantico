ADR-002 - Configuración del buscador léxico (EVA-03)
Estado: Aceptada

1. Contexto
La línea base del buscador indexaba el texto sin limpieza, de modo que palabras como "de" o "cómo" aportaban similitud. Con el conjunto de evaluación de EVA-01 y las métricas de EVA-02 obtuvo nDCG@5 = 0.808 y MRR = 0.896.

2. Decisión
El buscador usa TF-IDF con similitud coseno, n-gramas (1, 2), eliminación de stopwords en español, stemming Snowball en español y el título repetido dos veces. No se aplica umbral mínimo de score. La configuración vive en SELECTED_CONFIG (app/search.py) y es la que usa por defecto el índice, incluida la API.

3. Alternativas evaluadas
N-gramas (1, 1) y (1, 3), TF sublineal, pesos de título, max_df, BM25 con 12 combinaciones de k1 y b, y umbrales de score. El detalle está en docs/experiments.md y en data/evaluation/reports/optimization_report.md.

4. Consecuencias
- nDCG@5 pasa de 0.808 a 0.895 y MRR de 0.896 a 0.963.
- Nueva dependencia: snowballstemmer (Python puro).
- La línea base sigue disponible como BASELINE_CONFIG para comparar.
- Si se cambia SELECTED_CONFIG hay que volver a ejecutar scripts.optimize_search; una prueba verifica que el código y selected_search_config.json coincidan.
- Solo quitar stopwords tiene evidencia estadística sólida; stemming y título x2 aportan poco (sus intervalos incluyen 0) y se conservan por la regla de selección.
- No se resuelven los falsos positivos en consultas fuera de dominio ni la brecha de vocabulario; son el motivo para evaluar búsqueda semántica.
