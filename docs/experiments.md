# Experimentos

## EVA-03: optimización del buscador TF-IDF

Reporte completo: `data/evaluation/reports/optimization_report.md`.
Métricas de las 160 configuraciones: `data/evaluation/reports/optimization_results.csv`.

### Reproducir

```powershell
docker compose run --rm api python -m scripts.optimize_search
docker compose run --rm api python -m scripts.evaluate --config selected
```

### Qué se probó

Se parte de la línea base de EVA-02 (TF-IDF, coseno, n-gramas (1, 2), sin
limpieza). Primero se cambió un parámetro a la vez y después se comparó una
cuadrícula de 160 configuraciones (64 TF-IDF y 96 BM25):

| Parámetro | Valores |
| --- | --- |
| N-gramas | (1, 1), (1, 2), (1, 3) |
| Stopwords en español | sí / no |
| Stemming (Snowball) | sí / no |
| TF sublineal | sí / no |
| Peso del título | x1, x2, x3 |
| `max_df` | 1.0, 0.8, 0.5 |
| Ranking | TF-IDF coseno / BM25 (k1 ∈ 0.9–2.0, b ∈ 0.4–1.0) |
| Umbral de score | 0 a 0.20 (TF-IDF) |

Criterio: nDCG@5 como métrica principal (declarada antes de los
experimentos) y MRR como secundaria. Entre las configuraciones a menos de
0.005 de nDCG@5 del mejor resultado se elige la que cambia menos parámetros
respecto a la línea base. Cada comparación usa bootstrap pareado por consulta.

### Resultado

Configuración seleccionada: **stopwords + stemming + título x2**
(`SELECTED_CONFIG` en `app/search.py`).

| Métrica | Línea base | Seleccionada |
| --- | --- | --- |
| nDCG@5 | 0.808 | **0.895** |
| MRR | 0.896 | **0.963** |
| Precision@1 | 0.850 | **0.950** |
| Recall@5 | 0.815 | **0.877** |

La mejora de nDCG@5 es +0.087 (IC 95 % [+0.030, +0.157]). Al elegir la
configuración con una mitad de las consultas y medir en la otra, la mejora en
datos no vistos fue +0.066.

### Hallazgos

- **Quitar stopwords es lo que más aporta** y es el único componente con
  evidencia sólida (+0.062 al quitarlo de la configuración elegida; el
  intervalo no incluye 0).
- **Stemming (+0.011) y título x2 (+0.009) aportan poco**: sus intervalos
  incluyen 0, así que podrían ser ruido. Se mantienen porque la regla de
  selección los incluyó, son baratos y tienen sentido lingüístico. Si se
  prefiere evitar la dependencia de `snowballstemmer`, quitar el stemming
  cuesta aproximadamente 0.01 de nDCG@5.
- **BM25 no supera a TF-IDF** una vez limpiado el texto (mejor BM25: 0.872
  contra 0.896 del mejor TF-IDF).
- **N-gramas:** (1, 3) tiende a empeorar (−0.015 de nDCG@5, con el intervalo apenas
  incluyendo 0) y (1, 1) no se distingue de (1, 2).
- **El umbral de score no sirve.** Las consultas fuera de dominio obtienen
  scores (0.055–0.238) dentro del rango de consultas legítimas (0.047–0.373),
  por lo que cualquier umbral que quite falsos positivos también deja vacías
  consultas con respuesta. Los falsos positivos siguen en 100 %.
- **La brecha de vocabulario sigue abierta.** Paráfrasis/sinónimo pasa de
  0.558 a 0.717 de nDCG@5, pero sigue siendo la categoría más débil. El
  stemming de Snowball no une todas las variantes (por ejemplo,
  "autentican" y "autenticación" quedan en raíces distintas).

### Limitaciones

- 40 consultas con respuesta es una muestra pequeña; las diferencias de
  milésimas no son concluyentes.
- Los juicios de relevancia los hizo una sola persona (EVA-01).
- La cuadrícula es grande para el tamaño del conjunto, por lo que la mejora
  de la configuración elegida está algo inflada.

### Siguientes pasos sugeridos

- Búsqueda semántica con embeddings para la brecha de vocabulario y para
  decidir cuándo no hay respuesta.
- Ampliar el conjunto de evaluación y que otra persona revise los juicios de
  relevancia 1.

## EVA-04: certificación funcional del buscador

Reporte completo: `data/evaluation/reports/search_certification.md`
(y `search_certification.json`).

### Reproducir

```powershell
docker compose run --rm api python -m scripts.certify_search
docker compose run --rm api python -m pytest tests/test_search_certification.py
```

El script termina con código 1 si el dictamen es NO CERTIFICADO.

### Qué se certifica

El sistema tal como lo usa la API: `POST /search` sobre el índice de
`get_search_index` (corpus original más documentos registrados con
clasificación guardada) con la configuración final de EVA-03. Son 29
controles en cuatro áreas: calidad de recuperación, contrato de la API,
indexación de documentos registrados (DAT-04) y operación. Cada control tiene
un criterio y una gravedad: **bloqueante** (si falla, no se certifica) o **no
bloqueante** (se certifica con observaciones).

Los umbrales son una propuesta, porque los criterios de aceptación de la
tarea estaban vacíos. Se ajustan en `CRITERIA` (`app/certification.py`).

### Dónde está DAT-04 en el código

- Indexación: `classify_and_save_document` (`app/document_registry_api.py`)
  marca el documento como buscable y vacía el caché del índice;
  `load_registered_uploads` (`app/search.py`) construye las filas de los
  documentos cargados; `get_search_index` (`app/search_api.py`) los incluye.
- Validación humana: no hay ruta ni función que registre validaciones
  `confirmed`/`corrected` ni cambie `document_status`.

### Resultado

Dictamen: **NO CERTIFICADO**, por un único control bloqueante (OPS-01). Los
otros 21 controles bloqueantes se superan.

| Área | Resultado |
| --- | --- |
| Calidad (nDCG@5 0.895, MRR 0.963, HitRate@5 0.975, Recall@5 0.877) | Cumple los 8 controles bloqueantes |
| Contrato de la API (estructura, `top_k`, determinismo, robustez, rendimiento) | Cumple los 7 bloqueantes |
| Indexación DAT-04 (no buscable sin clasificar, indexa al guardar, persiste, excluye archivados y archivos alterados, no degrada el corpus) | Cumple los 6 bloqueantes |
| Operación | **No cumple el arranque en frío** |

### Hallazgos abiertos

| ID | Gravedad | Hallazgo |
| --- | --- | --- |
| OPS-01 | Bloqueante | Con la base sin migrar, `/search` responde 500 para todas las consultas, incluso las del corpus original, y el README no menciona `alembic upgrade head`. |
| API-07 | No bloqueante | Una consulta en blanco devuelve 500 en lugar de 422. |
| IDX-07 | No bloqueante | Un documento con estado `rejected` sigue apareciendo en la búsqueda. |
| IDX-08 | No bloqueante | No se encontró la validación humana de DAT-04 en el código recibido. |
| OPS-02 | No bloqueante | `GET /documents`, documentado en el README, devuelve 404 porque `get_documents` perdió su decorador. |
| CAL-09 | No bloqueante | 100 % de falsos positivos en consultas fuera de dominio (limitación de EVA-03). |
| CAL-10 | No bloqueante | Paráfrasis/sinónimo queda en nDCG@5 0.717, bajo el mínimo propuesto de 0.75. |
| CAL-11 | No bloqueante | La consulta «1.4» no devuelve resultados (el tokenizador descarta tokens de un carácter). |

Las correcciones de OPS-01, API-07, IDX-07 y OPS-02 se probaron en una copia
del repositorio: con ellas el dictamen pasa a CERTIFICADO CON OBSERVACIONES y
las pruebas existentes siguen pasando. Están en el parche opcional
`opcional_correcciones_certificacion.patch`, que no está aplicado.

### Limitaciones

- No se probó Docker; todo corrió con Python directamente.
- Las pruebas con base de datos usan el esquema de los modelos (`create_all`),
  no las migraciones de Alembic.
- No cubre la interfaz Streamlit, concurrencia, seguridad ni corpus grandes.
- Las 40 consultas con respuesta las redactó una sola persona.
