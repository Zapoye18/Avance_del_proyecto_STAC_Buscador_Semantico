# Conjunto de evaluación del buscador (EVA-01)

Consultas y juicios de relevancia para medir la calidad del buscador TF-IDF
sobre `data/corpus/`.

## Archivos

### `search_queries.csv`

| Columna | Descripción |
| --- | --- |
| `query_id` | Identificador de la consulta (`Q01`, `Q02`, ...). |
| `query` | Texto tal como lo escribiría un usuario. |
| `category` | Tipo de consulta (ver abajo). |
| `expects_results` | `true` si existe al menos un documento relevante; `false` para consultas fuera del dominio. |
| `notes` | Qué dificultad concreta pone a prueba la consulta. |

Categorías:

- `palabra_clave`: identificadores o términos exactos (`TKT-5531`, `matchmaking`).
- `lenguaje_natural`: preguntas completas con vocabulario cercano al de los documentos.
- `parafrasis_sinonimo`: el usuario usa palabras distintas a las del documento
  (por ejemplo, "mochila" por inventario o "va lento" por caídas de FPS).
  Es donde TF-IDF léxico debería fallar más.
- `multi_documento`: la respuesta está repartida en varios documentos.
- `sin_respuesta`: consultas fuera de dominio; miden falsos positivos.

### `search_relevance.csv`

| Columna | Descripción |
| --- | --- |
| `query_id` | Consulta evaluada. |
| `document_id` | Nombre del archivo sin `.txt`; coincide con `document_id` que devuelve `/search`. |
| `document_code` | Código del encabezado (`DIS-01`, `ING-02`...), solo para lectura humana. |
| `relevance` | Relevancia graduada: `2` o `1` (ver abajo). |
| `justification` | Por qué el documento es relevante. |

Escala de relevancia:

- `2` — **Responde directamente** la consulta. Es lo que se espera ver en las primeras posiciones.
- `1` — **Aporta contexto útil**: cita el tema, lo implementa o lo complementa, pero no es la fuente principal.
- Ausente — no relevante (relevancia 0 implícita).

La escala graduada permite calcular nDCG; para métricas binarias (Precision@k, Recall@k, MRR)
se puede considerar relevante `relevance >= 1`, o solo `relevance == 2` para una versión estricta.

## Cómo se construyó

1. Se leyeron los 48 documentos del corpus.
2. Cada consulta se redactó a partir del contenido de los documentos y los juicios
   se asignaron **sin consultar el ranking del buscador**, para no sesgar la evaluación hacia TF-IDF.
3. Se incluyeron trampas deliberadas: sinónimos, términos ambiguos (`nivel`, `voces`),
   documentos en borrador, valores que cambiaron entre versiones y consultas sin respuesta.

## Mantenimiento

`tests/test_evaluation_dataset.py` valida que los archivos sean consistentes con el corpus.
Si se agrega, renombra o elimina un documento, hay que actualizar `search_relevance.csv`.
