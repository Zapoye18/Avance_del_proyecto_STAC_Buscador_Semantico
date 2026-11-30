# Certificación funcional del sistema de búsqueda (EVA-04)

## Dictamen: NO CERTIFICADO

- Controles superados: **21 de 29**.
- Controles bloqueantes superados: **21 de 22**.
- Hallazgos abiertos: **8** (1 bloqueantes).

No se certifica mientras haya controles bloqueantes sin superar (OPS-01). Al corregirlos y volver a ejecutar `python -m scripts.certify_search`, el dictamen se recalcula solo.

## Qué se certificó

El sistema de búsqueda tal como lo usa la API: `POST /search` sobre el índice de `get_search_index` (corpus original más documentos registrados con clasificación guardada) con la configuración final de EVA-03.

- Configuración: {"ngram_range": [1, 2], "remove_stopwords": true, "stemming": true, "sublinear_tf": false, "title_weight": 2, "max_df": 1.0, "ranking": "tfidf", "bm25_k1": 1.2, "bm25_b": 0.75, "min_score": 0.0}
- Conjunto de evaluación: `search_queries.csv` (52dc251b4dd0) y `search_relevance.csv` (68d9539982ae).
- Entorno: Python 3.12.3, scikit-learn 1.9.1.
- Las pruebas con base de datos usan SQLite y una carpeta de documentos temporales y el clasificador SVM real; no tocan los datos reales.

## Criterios

Los criterios de aceptación de la tarea estaban vacíos, por lo que los umbrales son una **propuesta**; se ajustan en `CRITERIA` (`app/certification.py`).

- **Bloqueante:** si falla, el sistema no se certifica.
- **No bloqueante:** si falla, se certifica con observaciones.

| Parámetro | Valor |
|---|---|
| `min_ndcg5` | 0.85 |
| `min_mrr` | 0.9 |
| `min_hit5` | 0.95 |
| `min_recall5` | 0.8 |
| `reproducibility_tolerance` | 0.001 |
| `category_regression_tolerance` | 0.02 |
| `min_category_ndcg5` | 0.75 |
| `max_false_positive_rate` | 0.25 |
| `isolation_tolerance` | 0.02 |
| `max_p95_ms` | 100.0 |
| `max_build_seconds` | 5.0 |
| `top_k_max` | 50 |

## Calidad de recuperación

| ID | Control | Criterio | Resultado | Estado | Gravedad |
|---|---|---|---|---|---|
| CAL-01 | nDCG@5 global | ≥ 0.85 | 0.895 (IC 95 % [0.827, 0.948]) | ✅ Cumple | Bloqueante |
| CAL-02 | MRR global | ≥ 0.9 | 0.963 | ✅ Cumple | Bloqueante |
| CAL-03 | HitRate@5 global | ≥ 0.95 | 0.975 | ✅ Cumple | Bloqueante |
| CAL-04 | Recall@5 global | ≥ 0.8 | 0.877 | ✅ Cumple | Bloqueante |
| CAL-05 | Reproduce los resultados de EVA-03 | misma configuración y nDCG@5 a ±0.001 | reporte EVA-03 0.8953, ahora 0.8953 (diferencia 0.0000); configuración igual | ✅ Cumple | Bloqueante |
| CAL-06 | Sin regresión por categoría frente a la línea base | nDCG@5 no baja más de 0.02 | ninguna categoría empeora | ✅ Cumple | Bloqueante |
| CAL-07 | Cobertura del corpus | 48 de 48 documentos indexados y recuperables por su título | 48/48 documentos indexados; 48/48 se recuperan en el top 5 con su propio título | ✅ Cumple | Bloqueante |
| CAL-08 | Conjunto de evaluación consistente con el corpus | todo juicio apunta a un documento indexado | 46 consultas; 0 juicios apuntan a documentos inexistentes | ✅ Cumple | Bloqueante |
| CAL-09 | Falsos positivos en consultas fuera de dominio | ≤ 25% | 100% de 6 consultas fuera de dominio devuelven resultados | ❌ No cumple | No bloqueante |
| CAL-10 | Calidad mínima por categoría | nDCG@5 ≥ 0.75 en cada categoría | parafrasis_sinonimo (0.717) | ❌ No cumple | No bloqueante |
| CAL-11 | Consultas con números de versión | «1.4» devuelve al menos un resultado | la consulta «1.4» devuelve 0 resultados | ❌ No cumple | No bloqueante |

## Contrato de la API

| ID | Control | Criterio | Resultado | Estado | Gravedad |
|---|---|---|---|---|---|
| API-01 | La API usa la configuración final | el índice de la API usa SELECTED_CONFIG | SELECTED_CONFIG | ✅ Cumple | Bloqueante |
| API-02 | Estructura y coherencia de la respuesta | campos exactos, scores en (0, 1] y descendentes, sin documentos repetidos, total_results coherente | 8 consultas correctas | ✅ Cumple | Bloqueante |
| API-03 | Validación de top_k y consulta | top_k respetado hasta 50; entradas inválidas devuelven 422 | correcto | ✅ Cumple | Bloqueante |
| API-04 | Determinismo | mismo resultado al repetir y al reconstruir el índice | idéntico en 4 ejecuciones | ✅ Cumple | Bloqueante |
| API-05 | Invariancia a mayúsculas y acentos | mismos documentos con y sin mayúsculas/acentos | 3 pares equivalentes | ✅ Cumple | Bloqueante |
| API-06 | Robustez ante entradas extrañas | HTTP 200 sin error con texto largo, SQL, HTML, unicode, emoji, byte nulo y números | 9 entradas sin error | ✅ Cumple | Bloqueante |
| API-07 | Consulta en blanco | responde 4xx, nunca 500 | '   ' → HTTP 500; '\t\n' → HTTP 500 | ❌ No cumple | No bloqueante |
| API-08 | Rendimiento | p95 ≤ 100 ms e índice en ≤ 5 s | p95 3.7 ms, mediana 3.3 ms (138 solicitudes); índice en 0.03 s | ✅ Cumple | Bloqueante |

## Indexación de documentos registrados (DAT-04)

| ID | Control | Criterio | Resultado | Estado | Gravedad |
|---|---|---|---|---|---|
| IDX-01 | Un documento cargado sin clasificar no se busca | no aparece en la búsqueda y queda no buscable | estado pending, buscable=0; apariciones antes de clasificar: 0 | ✅ Cumple | Bloqueante |
| IDX-02 | Al guardar la clasificación se indexa de inmediato | aparece una vez, con el departamento predicho por el SVM | clasificación HTTP 201 → ingenieria; en búsqueda: ingenieria; BD: pending/buscable=1 | ✅ Cumple | Bloqueante |
| IDX-03 | Persistencia del índice | tras reiniciar la API el documento sigue apareciendo | tras vaciar el índice en memoria el documento reaparece | ✅ Cumple | Bloqueante |
| IDX-04 | Documentos archivados | no aparecen; reaparecen al restaurarlos | archivado: 0 apariciones; al restaurar: 1 | ✅ Cumple | Bloqueante |
| IDX-05 | Integridad del archivo físico | un archivo alterado o borrado se excluye sin error | archivo alterado → HTTP 200, 0 apariciones; archivo borrado → HTTP 200, 0 apariciones | ✅ Cumple | Bloqueante |
| IDX-06 | Aislamiento del corpus original | registrar documentos no baja el nDCG@5 más de 0.02 | con 2 documentos registrados nDCG@5 = 0.895 (solo corpus: 0.895) | ✅ Cumple | Bloqueante |
| IDX-07 | Documentos rechazados | un documento «rejected» no aparece en la búsqueda | documento con estado «rejected»: 1 apariciones en búsqueda | ❌ No cumple | No bloqueante |
| IDX-08 | Existe la validación humana | hay ruta o código que registre validaciones confirmed/corrected | rutas de validación: ninguna; código que registra validaciones: ninguno | ❌ No cumple | No bloqueante |

## Operación

| ID | Control | Criterio | Resultado | Estado | Gravedad |
|---|---|---|---|---|---|
| OPS-01 | Arranque en frío | con la base sin migrar /search responde, o el README documenta cómo migrar | base sin migrar: /search responde HTTP 500; README documenta «alembic upgrade»: no | ❌ No cumple | Bloqueante |
| OPS-02 | Rutas documentadas en el README | GET /documents existe si el README lo documenta | README documenta GET /documents: sí; la ruta no existe (HTTP 404) | ❌ No cumple | No bloqueante |

## Hallazgos abiertos

### OPS-01: Arranque en frío (bloqueante)

- **Qué ocurre:** base sin migrar: /search responde HTTP 500; README documenta «alembic upgrade»: no.
- **Detalle:** Con la base vacía la API consulta la tabla documents y falla para todas las consultas, incluidas las del corpus original. Se resuelve documentando (y ejecutando) «alembic upgrade head» antes de iniciar, o haciendo que la búsqueda ignore la base cuando no está migrada.
- **Corrección sugerida:** Agregar al README, antes de `docker compose up api`, el paso `docker compose run --rm api alembic upgrade head` (comprobado: crea las 9 tablas). Alternativa: que `load_registered_uploads` capture `sqlalchemy.exc.OperationalError` y devuelva `[]`, para que el corpus siga siendo buscable aunque la base no esté migrada.

### API-07: Consulta en blanco (no bloqueante)

- **Qué ocurre:** '   ' → HTTP 500; '\t\n' → HTTP 500.
- **Detalle:** Una consulta en blanco provoca error 500 en lugar de 422. Se origina en DocumentSearchIndex.search (ValueError) que la API no captura; la interfaz web ya lo evita.
- **Corrección sugerida:** En `app/search_api.py`, capturar el `ValueError` de `index.search` y responder `HTTPException(status_code=422)`, o validar `query.strip()` en `SearchRequest`.

### CAL-09: Falsos positivos en consultas fuera de dominio (no bloqueante)

- **Qué ocurre:** 100% de 6 consultas fuera de dominio devuelven resultados.
- **Detalle:** Limitación conocida de TF-IDF (EVA-03): ningún umbral de score separa consultas fuera de dominio de las legítimas.
- **Corrección sugerida:** No se corrige con ajustes léxicos (EVA-03). Evaluar búsqueda semántica con embeddings y un umbral calibrado.

### CAL-10: Calidad mínima por categoría (no bloqueante)

- **Qué ocurre:** parafrasis_sinonimo (0.717).
- **Detalle:** La brecha de vocabulario no se resuelve con ajustes léxicos; requiere búsqueda semántica.
- **Corrección sugerida:** Igual que CAL-09: la brecha de vocabulario requiere búsqueda semántica.

### CAL-11: Consultas con números de versión (no bloqueante)

- **Qué ocurre:** la consulta «1.4» devuelve 0 resultados.
- **Detalle:** El tokenizador descarta tokens de un carácter, de modo que versiones como «1.4» no se pueden buscar solas.
- **Corrección sugerida:** Ajustar el `token_pattern` de `SpanishAnalyzer` para conservar tokens de un carácter o números como «1.4», y volver a correr EVA-03 para medir el efecto.

### IDX-07: Documentos rechazados (no bloqueante)

- **Qué ocurre:** documento con estado «rejected»: 1 apariciones en búsqueda.
- **Detalle:** load_registered_uploads solo excluye el estado «archived». Hoy ninguna ruta asigna «rejected», pero cuando exista la validación humana estos documentos seguirían apareciendo.
- **Corrección sugerida:** En `load_registered_uploads` excluir también el estado `rejected`: `Document.document_status.notin_(("archived", "rejected"))`.

### IDX-08: Existe la validación humana (no bloqueante)

- **Qué ocurre:** rutas de validación: ninguna; código que registra validaciones: ninguno.
- **Detalle:** La tabla validations y el estado «validated» existen, pero no hay código que cree validaciones «confirmed»/«corrected» ni cambie el estado del documento.
- **Corrección sugerida:** Confirmar dónde está implementado el flujo de validación humana de DAT-04: en el código recibido no hay ruta ni función que registre validaciones `confirmed`/`corrected` ni que cambie `document_status`.

### OPS-02: Rutas documentadas en el README (no bloqueante)

- **Qué ocurre:** README documenta GET /documents: sí; la ruta no existe (HTTP 404).
- **Detalle:** En app/main.py la función get_documents perdió su decorador @app.get("/documents").
- **Corrección sugerida:** Restaurar `@app.get("/documents")` sobre `get_documents` en `app/main.py`, o actualizar el README.

## Alcance y límites de esta certificación

- No se probó Docker ni `docker compose`; todo corrió con Python directamente. Las migraciones de Alembic se verificaron aparte; las pruebas usan el esquema de los modelos (`create_all`).
- No cubre la interfaz Streamlit, concurrencia ni carga, autenticación o seguridad, ni corpus de mayor tamaño.
- La calidad se mide con 40 consultas con respuesta redactadas por una sola persona (EVA-01); los intervalos de confianza son amplios.
- Las latencias se midieron en este entorno y varían entre corridas y equipos.
- Los resultados de DAT-04 reflejan el código recibido; si la validación humana está en otra rama, esos controles deben volver a ejecutarse.

## Cómo reproducir

```powershell
docker compose run --rm api python -m scripts.certify_search
docker compose run --rm api python -m pytest tests/test_search_certification.py
```
