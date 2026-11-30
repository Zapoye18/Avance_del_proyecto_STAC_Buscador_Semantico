# GOV-03 — Control de calidad y versiones de modelos

**Proyecto:** Norte Lúdico AI  
**Dependencias:** DAT-04 (indexación y validación de documentos registrados), EVA-02 (métricas y línea base de evaluación); se apoya en GOV-01 (política) y GOV-02 (auditoría)  
**Entregable:** Registro de versiones y política de mantenimiento del modelo  
**Estado:** Propuesta para aprobación del equipo  
**Revisión del código:** 2026-11-29

## 1. Propósito y alcance

Este documento define cómo se identifica, evalúa, aprueba, cambia y mantiene
cada modelo del sistema, y deja el **registro de versiones** vigente. Concreta
la sección 12 de `docs/data_governance.md` (GOV-01), que ya exige versionar los
modelos, no sobrescribirlos y aprobar los reentrenamientos, pero no dice con qué
criterios ni con qué procedimiento.

Se aplica a dos componentes que cambian el resultado que ve el usuario:

- **El clasificador de departamentos** (`svm_v1`): TF-IDF y SVM lineal, entrenado
  con el corpus inicial.
- **La configuración del buscador** (`SELECTED_CONFIG`): no se entrena, pero
  cambiarla altera los resultados igual que cambiar un modelo, por lo que se
  versiona con el mismo rigor (ADR-002).

Los criterios de aceptación de la tarea estaban vacíos, así que los umbrales de
la sección 5 son una **propuesta** (decisiones M-1 a M-3). Se calibraron con las
métricas que el modelo vigente tiene hoy; no son un estándar externo.

**Cómo leer este documento.** Cada regla es una exigencia. La sección 9 indica
cuáles ya cumple el código y cuáles no, para no confundir lo que se exige con lo
que ya existe.

**Relación con las dependencias.** EVA-02 aporta las métricas y la línea base
con las que se describe cada configuración de búsqueda. DAT-04 aporta el flujo de
documentos registrados y clasificados; su validación humana será la fuente de
etiquetas corregidas para reentrenar y de la tasa de corrección que se vigila en
la sección 7.3. Esa validación todavía no existe en el código (hallazgo IDX-08
de la certificación).

## 2. Qué es una versión

Una versión de clasificador queda definida por **todo** lo siguiente. Si cambia
cualquiera de estos elementos, es otra versión y debe pasar por la sección 5.

| Elemento | Dónde se fija hoy |
|---|---|
| Artefacto serializado (`.joblib`) y su SHA-256 | `models/classifier/`, `model_versions.artifact_sha256` |
| Datos de entrenamiento (SHA-256 del dataset con saltos de línea normalizados) | `data/training/documents_body.csv` |
| Preprocesamiento (`admin_cleanup`, configuración C) | `app/preprocessing.py` |
| Algoritmo e hiperparámetros | `scripts/train_svm_v1.py` |
| Validación usada para medirlo (`StratifiedKFold`, 4 particiones, `random_state` 42) | `scripts/train.py` |
| Versión de scikit-learn | `svm_v1_metrics.json` |
| Métricas | `svm_v1_metrics.json` |

**El código de preprocesamiento forma parte de la versión.** El pipeline guarda
la función `transform_model_text` *por nombre*, no su código: el `.joblib` no la
contiene. Cambiar `app/preprocessing.py` (también `prepare_for_classification` y
`app/extraction.py`, que se ejecutan antes del modelo) cambia lo que el modelo
predice sin cambiar su hash. Por eso un cambio en esos archivos se trata como un
cambio de modelo (sección 7.1).

Una versión de configuración de búsqueda queda definida por los parámetros de
`SearchConfig`, su huella (`config_sha256_16`, la misma que escribe el evento
`index.rebuilt`) y el conjunto de evaluación de EVA-01 con el que se midió.

## 3. Estados y ciclo de vida de una versión

| Estado | Significado |
|---|---|
| `experimental` | Entrenada para comparar. No se usa en la API ni se registra en `model_versions`. |
| `candidate` | Cumple las compuertas de la sección 5 y espera aprobación. |
| `active` | La que usa la API. **Solo hay una** de cada componente. |
| `retired` | Sustituida. Se conserva para reproducir resultados y para revertir. |
| `reference` | Solo para configuraciones de búsqueda: la línea base, que se conserva para comparar. |

Transiciones permitidas: `experimental` → `candidate` → `active` → `retired`, y
`retired` → `active` (reversión, sección 6.3). Una versión nunca vuelve a
`experimental` ni se borra.

**Nombres.** `<algoritmo>_v<N>`, con `N` creciente (`svm_v1`, `svm_v2`). El
nombre se usa una sola vez: un modelo reentrenado es una versión nueva, nunca
`svm_v1` con otro contenido. Las configuraciones de búsqueda usan `tfidf_<descripción>`
y se justifican en un ADR.

## 4. Registro de versiones

### 4.1 Dónde vive

| Registro | Contenido | Para qué |
|---|---|---|
| `models/classifier/registry.json` | Todas las versiones con artefacto, hash, datos, métricas, validación y estado. | Fuente documental. Lo verifica `scripts/verify_model_registry.py` y `tests/test_model_registry.py`. |
| Tabla `model_versions` | Nombre, algoritmo, ruta, `artifact_sha256`. | Fuente operativa: la API compara el hash antes de clasificar un documento registrado. |

`registry.json` no sustituye a `model_versions`: describe más cosas (métricas,
datos, aprobación) y también las versiones que la API nunca usó.

### 4.2 Clasificadores

SHA-256 completos en `registry.json`. Métricas de validación cruzada
estratificada (4 particiones) sobre `documents_body.csv`, 48 documentos.

| Versión | Estado | Algoritmo | Accuracy | F1 macro | SHA-256 (12 primeros) |
|---|---|---|---|---|---|
| `svm_v1` | `active` | LinearSVC con `admin_cleanup` | 0.8333 | 0.8343 | `f6a5690a77d8` |
| `naive_bayes` | `experimental` | MultinomialNB | 0.7917 | 0.7899 | `568fab66b998` |
| `svm` | `experimental` | LinearSVC sin `admin_cleanup` | 0.7917 | 0.7899 | `c2dff74d4b02` |
| `logistic` | `experimental` | LogisticRegression | 0.7708 | 0.7714 | `6ceedf05735b` |

Dataset de las cuatro: `data/training/documents_body.csv`, huella
`3dadfb88c01a…` (SHA-256 con `\r\n` normalizado a `\n`).

**Por qué `svm_v1` y no `naive_bayes`.** `comparison.json` marca
`best_f1_macro: naive_bayes` porque `svm_v1` no entra en esa comparación: se
entrenó después con `scripts/train_svm_v1.py`, que añade el paso `admin_cleanup`.
Con el mismo dataset y la misma validación, `svm_v1` obtiene F1 macro 0.8343
frente a 0.7899 (+0.044, unos dos documentos más acertados de 48). Ese campo de
`comparison.json` no debe leerse como el modelo elegido.

**Detalle de `svm_v1` por departamento** (reproducido el 2026-11-29; el
repositorio no lo guardaba):

| Departamento | Precisión | Recall |
|---|---|---|
| `audiovisual` | 1.000 | 1.000 |
| `calidad` | 0.600 | 0.750 |
| `diseno` | 0.875 | 0.875 |
| `ingenieria` | 0.833 | 0.625 |
| `negocio` | 0.875 | 0.875 |
| `operacion` | 0.875 | 0.875 |

Los 8 errores de 48 se concentran en la frontera `calidad` ↔ `ingenieria`
(por ejemplo C2_01 y C2_05, de ingeniería, que el modelo manda a calidad). La
matriz de confusión está en `registry.json` y los documentos mal clasificados se
listan con `scripts.inspect_classification_errors`. Es la debilidad a vigilar al
reentrenar.

**Cómo se verificó el registro de `svm_v1`:** el artefacto es un pipeline
`admin_cleanup → TfidfVectorizer → LinearSVC` con los parámetros declarados;
sus predicciones sobre los 48 documentos coinciden con las de un reentrenamiento
con el dataset registrado, y la validación cruzada reproduce exactamente
accuracy 0.8333 y F1 macro 0.8343.

### 4.3 Configuraciones de búsqueda

| Versión | Estado | Parámetros | nDCG@5 | MRR | Huella |
|---|---|---|---|---|---|
| `tfidf_baseline` | `reference` | TF-IDF coseno, n-gramas (1, 2), sin limpieza | 0.808 | 0.896 | `3b2f734c63e5b0a5` |
| `tfidf_selected` | `active` | Stopwords + stemming + título x2 (ADR-002) | 0.895 | 0.963 | `909448773b26db2c` |

Medidas con el conjunto de evaluación de EVA-01 (40 consultas con respuesta).
El análisis y las alternativas descartadas están en `docs/experiments.md`.

### 4.4 Lo que el registro todavía no puede decir

- **Fecha de entrenamiento y responsable de la aprobación**: ningún archivo del
  repositorio los registra. Los campos `trained_at` y `approved_by` existen en
  `registry.json` y están vacíos (`null`) para no inventarlos.
- **Hiperparámetros en la base**: `model_versions.config_json` se guarda como
  `"{}"` al registrar el modelo. La configuración real solo está en el código y
  en `registry.json`.
- **Si la base registró el mismo hash que el repositorio**: la base de datos no
  forma parte del repositorio y no se pudo comprobar. Si la base se creó con otro
  `svm_v1.joblib`, la API devolverá 409 (sección 8).

## 5. Control de calidad

### 5.1 Límites de la medición

Conviene tenerlos presentes antes de fijar umbrales:

- Con 48 documentos, **un documento equivale a 2.1 puntos de accuracy**. Una
  diferencia menor que eso no distingue un modelo mejor de uno con suerte.
- No hay conjunto de prueba aparte: la métrica es de validación cruzada sobre
  los mismos datos con los que se eligió el preprocesamiento (configuración C).
  La estimación es probablemente optimista.
- El modelo final se entrena con los 48 documentos, así que no existe una
  medición sobre documentos que no haya visto.

### 5.2 Compuertas para registrar y promover una versión

Una versión no pasa a `candidate` sin cumplir las bloqueantes. «Vigente» es el
clasificador `active`; los valores entre paréntesis son los de `svm_v1`.

| # | Control | Criterio propuesto | Gravedad | Se comprueba con |
|---|---|---|---|---|
| Q-01 | Datos válidos | `load_dataset` sin errores: 6 departamentos, sin duplicados, etiquetas del catálogo, ejemplos suficientes por partición | Bloqueante | `scripts/train.py` |
| Q-02 | Reproducibilidad | Repetir el entrenamiento con el mismo dataset y `random_state` 42 da las mismas métricas (tolerancia 0.0001) | Bloqueante | Reentrenar en una copia |
| Q-03 | Piso de calidad | F1 macro ≥ 0.80 y accuracy ≥ 0.80 (0.834 / 0.833) | Bloqueante | Reporte de entrenamiento |
| Q-04 | Recall por departamento | Ningún departamento por debajo de 0.60 (mínimo 0.625, `ingenieria`) | Bloqueante | Reporte por departamento |
| Q-05 | Sin regresión | F1 macro ≥ F1 macro vigente − 0.02 | Bloqueante | Comparación con la vigente |
| Q-06 | Mejora que justifique el cambio | F1 macro ≥ vigente + 0.02, o justificación escrita aprobada (mantenimiento, seguridad, dependencias) | Bloqueante para promover | Comparación y justificación |
| Q-07 | Misma medición | `StratifiedKFold`, 4 particiones, `random_state` 42. Si cambia, se vuelve a medir también la vigente con la nueva validación | Bloqueante | Reporte de entrenamiento |
| Q-08 | Pruebas automáticas | `pytest` sin fallos | Bloqueante | `docker compose run --rm api pytest` |
| Q-09 | Integridad del registro | `verify_model_registry` sin diferencias | Bloqueante | `python -m scripts.verify_model_registry` |
| Q-10 | Certificación del buscador | Sin controles bloqueantes fallidos, cuando cambia `SELECTED_CONFIG` o el corpus indexado | Bloqueante cuando aplica | `python -m scripts.certify_search` |
| Q-11 | Prueba de humo | Los documentos de `data/incoming/` se clasifican en su departamento (hoy: `documento_prueba` → `audiovisual`, `documento_prueba_ventas` → `negocio`) | No bloqueante | `scripts.predict_document` |
| Q-12 | Revisión de errores | Se revisaron los documentos mal clasificados y se anotó si el error es del modelo o de la etiqueta | No bloqueante | `scripts.inspect_classification_errors` |

**La reproducibilidad se prueba con métricas y predicciones, no con el hash.**
En la revisión del 2026-11-29, dos reentrenamientos en un mismo entorno dieron
archivos idénticos byte a byte, pero ninguno coincidió con el `svm_v1.joblib` del
repositorio, que se generó en otro entorno. El hash identifica un archivo
concreto; no demuestra que el entrenamiento se pueda rehacer.

### 5.3 Configuración de búsqueda

Se aplica la sección 12.4 de GOV-01: cambiar `SELECTED_CONFIG` exige repetir
`scripts.optimize_search` y `scripts.certify_search`, y no se entrega con
dictamen NO CERTIFICADO. Los umbrales de calidad son los de `CRITERIA` en
`app/certification.py` (nDCG@5 ≥ 0.85, MRR ≥ 0.90, HitRate@5 ≥ 0.95,
Recall@5 ≥ 0.80); este documento no los duplica. La nueva configuración se
describe en un ADR y se añade a `registry.json` con su huella.

## 6. Promoción, reversión y retiro

### 6.1 Promover una versión nueva

1. **Entrenar con nombre nuevo** (`svm_v2`), sin tocar el archivo de la versión
   activa. Hoy `scripts/train_svm_v1.py` tiene el nombre fijo y sobrescribiría
   `svm_v1.joblib`; hay que resolverlo antes del primer reentrenamiento (M-4).
2. **Evaluar** con las compuertas Q-01 a Q-08 y guardar el reporte completo
   (global, por departamento y matriz de confusión).
3. **Registrar** en `registry.json` como `candidate`: artefacto, SHA-256, huella
   del dataset, métricas, fecha de entrenamiento y responsable. Ejecutar Q-09.
4. **Aprobar.** El Responsable de gobernanza aprueba (GOV-01, sección 12.3) y
   se anotan `approved_by` y la fecha en el registro y en `docs/decisions/`.
5. **Activar.** El Administrador técnico cambia el modelo que usa la API (hoy
   se fija en `app/classification.py` y se comprueba en
   `app/document_registry_api.py`) y **reinicia la API**: el modelo se guarda
   en memoria con `lru_cache` y no detecta que el archivo cambió. La versión
   anterior pasa a `retired`. Al clasificar un documento registrado, el modelo
   nuevo se inscribe en `model_versions` y se emite `model.registered`.
6. **Verificar**: Q-08, Q-09 y Q-10 si aplica.

### 6.2 Qué pasa con lo ya clasificado

Cada fila de `classifications` guarda el `model_version_id` que la produjo, así
que las predicciones anteriores siguen atribuidas a su versión. No se
reclasifican automáticamente: reclasificar es una decisión del Propietario de
contenido y genera registros nuevos, sin sobrescribir los viejos (GOV-01,
principio 3).

### 6.3 Revertir

Si una versión nueva se comporta peor que la anterior, se vuelve a activar la
anterior (`retired` → `active`) con la misma aprobación de 6.1 y se anota el
motivo en `docs/decisions/`. Esto solo es posible si el artefacto retirado se
conservó y su hash sigue coincidiendo con el registro, por eso no se borran
(sección 7.4). Nunca se restaura un artefacto cuyo hash no coincide.

### 6.4 Retirar

Una versión sustituida pasa a `retired` y conserva su artefacto, su hash y su
registro. No se elimina (GOV-01, sección 10: las versiones de modelo no se
borran).

## 7. Política de mantenimiento

### 7.1 Cuándo hay que reevaluar

| Evento | Qué se hace | Quién |
|---|---|---|
| Cambia el corpus (alta, baja o corrección de etiqueta) | Regenerar el dataset (`prepare_corpus`), decidir si se reentrena y revisar `data/evaluation/` (GOV-01, 8.4 y 12.5). `verify_model_registry` avisa porque la huella del dataset deja de coincidir. | Propietario de contenido y Administrador técnico |
| Cambia `app/preprocessing.py`, `prepare_for_classification` o `app/extraction.py` | Repetir Q-02 a Q-04 sobre la versión activa aunque su hash no haya cambiado. Si las métricas cambian, se publica una versión nueva. | Administrador técnico |
| Cambia scikit-learn, numpy, joblib o Python | Comprobar que el artefacto carga y que sus métricas se reproducen (Q-02). Si no carga o difiere, se reentrena como versión nueva. `pyproject.toml` permite `scikit-learn>=1.5,<2.0`, un rango amplio para archivos que dependen de la versión; conviene fijar la versión exacta en la imagen de Docker. | Administrador técnico |
| Cambia `SELECTED_CONFIG` | Sección 5.3: optimizar, certificar, ADR y registro. | Responsable de gobernanza aprueba |
| La tasa de corrección supera el umbral (7.3) | Evaluar un reentrenamiento con el corpus y las validaciones aprobadas (GOV-01, 12.3). | Responsable de gobernanza |
| El hash de un modelo no coincide | Incidente (GOV-01, sección 15): la clasificación ya se bloquea con 409; se investiga antes de reanudar. | Administrador técnico |
| Cierre de hito o entrega | Lista de revisión de 7.2. | Responsable de gobernanza |

### 7.2 Lista de revisión antes de cada entrega

- [ ] `python -m scripts.verify_model_registry` sin diferencias.
- [ ] `pytest` sin fallos.
- [ ] `python -m scripts.certify_search` sin controles bloqueantes fallidos.
- [ ] Las métricas de la versión activa se reproducen (Q-02) **en una copia del
      repositorio**. No ejecute `scripts.train_svm_v1` sobre el repositorio de
      trabajo: reescribe `models/classifier/svm_v1.joblib` y la API dejaría de
      aceptar el artefacto si la base ya guarda el hash anterior.
- [ ] `registry.json` refleja los modelos presentes y `docs/decisions/` los
      cambios hechos desde la entrega anterior.
- [ ] Respaldo de `models/` hecho (GOV-01, 14.2).

### 7.3 Seguimiento en operación

Hoy se puede contar cuántas clasificaciones hizo cada versión
(`classification.saved` en `scripts.audit_report list`) y qué departamentos
predice. **No se puede medir la exactitud real**, porque no existe el flujo de
validación humana que diría si la predicción era correcta (IDX-08).

Cuando exista, la señal principal será la **tasa de corrección**: validaciones
`corrected` entre el total de validaciones, calculada por versión de modelo. Se
propone revisar el modelo si supera 0.30 con al menos 20 validaciones (M-3). El
umbral parte de que la validación cruzada de `svm_v1` falla en 1 de cada 6
documentos (0.167); con pocas validaciones la tasa es muy ruidosa.

### 7.4 Retención

Las versiones de modelo, activas o retiradas, se conservan mientras dure el
proyecto junto con su registro (GOV-01, sección 10). Los modelos `experimental`
también, porque documentan la comparación inicial; si ocupan espacio o
confunden, se pueden retirar del directorio **solo** con aprobación y dejando su
fila en `registry.json` (M-6).

### 7.5 Responsables

Se usan los roles de GOV-01, sección 3. En esta tarea: el Administrador técnico
entrena, registra y verifica; el Responsable de gobernanza aprueba promociones,
reversiones y excepciones; el Propietario de contenido decide los cambios de
corpus; el Validador (cuando exista el flujo) aporta las correcciones. La
asignación de personas sigue pendiente (D-4 de GOV-01).

## 8. Seguridad del artefacto

Un archivo `.joblib` es un *pickle* y ejecuta código al cargarse. Solo se cargan
archivos de `models/classifier/` cuya versión esté en `registry.json`, y nunca
uno recibido de fuera.

La verificación de hash contra `model_versions` existe, pero solo en el flujo de
documentos registrados (`classify_and_save_document`). El endpoint `POST /classify`
carga `svm_v1.joblib` sin verificarlo, así que la afirmación de GOV-01 12.1
(«la API rechaza clasificar si el artefacto no coincide») hoy vale para un camino
y no para el otro (M-5).

## 9. Estado de cumplimiento

Estado al 2026-11-29, según el código revisado.

| # | Política | Estado | Evidencia o brecha |
|---|---|---|---|
| 1 | Cada modelo usado se registra con el hash de su artefacto | Implementado | `classify_and_save_document` crea la fila en `model_versions` y emite `model.registered`. |
| 2 | La API rechaza clasificar si el hash no coincide | Parcial | Devuelve 409 y registra `integrity.failed` en el flujo de documentos registrados; `POST /classify` no verifica (M-5). |
| 3 | Registro de versiones con datos, métricas y estado | Implementado | `models/classifier/registry.json`, verificado por `scripts/verify_model_registry.py` y su prueba. |
| 4 | Versiones inmutables y nombre único | Pendiente | `scripts/train_svm_v1.py` fija `svm_v1` y sobrescribe el archivo; el nombre está escrito en `classification.py` y `document_registry_api.py` (M-4). |
| 5 | Modelo activo declarado en un solo lugar | Pendiente | `models/classifier/active_model.txt` está vacío y no lo lee nadie; el activo está fijo en el código (M-6). |
| 6 | Configuración del modelo guardada en la base | Pendiente | `model_versions.config_json` queda en `"{}"`. |
| 7 | Métricas completas guardadas por versión | Parcial | `svm_v1_metrics.json` solo trae métricas globales; el detalle por departamento y la matriz de confusión no se guardaban y hoy solo están en `registry.json`. |
| 8 | Dataset de entrenamiento identificado por hash | Parcial | Registrado a mano en `registry.json` y verificado; el entrenamiento no lo escribe. |
| 9 | Misma validación para comparar versiones | Parcial | Mismas particiones y semilla, pero `comparison.json` no incluye a `svm_v1` y su campo `best_f1_macro` apunta a `naive_bayes`. |
| 10 | Fecha de entrenamiento y aprobación registradas | Pendiente | Campos vacíos en `registry.json`; ningún archivo las guarda. |
| 11 | Configuración de búsqueda versionada y verificada | Implementado | Prueba que une `SELECTED_CONFIG` con `selected_search_config.json`; `index.rebuilt` registra `config_sha256`. |
| 12 | Certificación del buscador antes de entregar | Implementado | `scripts.certify_search`; dictamen vigente CERTIFICADO CON OBSERVACIONES. |
| 13 | Cambios de preprocesamiento disparan reevaluación | Pendiente | Solo existe como regla de 7.1; ninguna prueba lo detecta. |
| 14 | Activación y retiro de un modelo auditados | Pendiente | Solo se audita el registro (`model.registered`); no hay acción para activar o retirar. |
| 15 | Seguimiento de la tasa de corrección | Pendiente | Depende de la validación humana (IDX-08). |
| 16 | Reversión probada | Pendiente | El procedimiento está definido (6.3), no se ha ejercitado. |

## 10. Decisiones pendientes de aprobación

- [ ] **M-1.** Confirmar los pisos de calidad de Q-03 y Q-04 (F1 macro y accuracy
  ≥ 0.80; recall por departamento ≥ 0.60).
- [ ] **M-2.** Confirmar el margen de 0.02 para reemplazar la versión activa
  (Q-05 y Q-06), equivalente a un documento de 48.
- [ ] **M-3.** Confirmar la alerta de tasa de corrección (0.30 con al menos 20
  validaciones). Solo aplica cuando exista la validación humana.
- [ ] **M-4.** Antes del primer reentrenamiento: que el nombre del modelo activo
  salga de un solo lugar y que el script de entrenamiento no sobrescriba una
  versión existente (recomendado). Hoy reentrenar `svm_v1` rompe la política.
- [ ] **M-5.** Verificar el hash también en `POST /classify` (recomendado).
- [ ] **M-6.** Decidir qué hacer con `active_model.txt` (usarlo como fuente del
  modelo activo o eliminarlo) y si se conservan en disco los modelos
  `experimental`.

## 11. Criterios de aceptación y revisión

La política se revisa al cerrar cada hito, cuando cambia el esquema de datos o
el procedimiento de entrenamiento, y antes de cualquier despliegue con más
usuarios. Los cambios se anotan en `docs/decisions/`.

Criterios de aceptación de GOV-03 (propuestos, porque estaban vacíos en la tarea):

- [x] Registro de versiones con artefacto, hash, datos, métricas y estado.
- [x] Registro verificable de forma automática contra los artefactos.
- [x] Compuertas de calidad con criterio y gravedad por control.
- [x] Procedimiento de promoción, reversión y retiro.
- [x] Política de mantenimiento con disparadores, responsables y retención.
- [x] Brechas entre la política y el código registradas.
- [ ] Decisiones M-1 a M-6 aprobadas por el equipo.
