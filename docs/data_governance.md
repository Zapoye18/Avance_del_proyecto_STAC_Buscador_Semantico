# GOV-01 — Políticas de gobernanza documental

**Proyecto:** Norte Lúdico AI  
**Dependencia:** DAT-01 (modelo de datos)  
**Estado:** Propuesta para aprobación del equipo  
**Revisión del código:** 2026-11-29

## 1. Propósito y alcance

Esta política define cómo se administran los documentos de Norte Lúdico AI y los
datos que se derivan de ellos: quién puede hacer qué, en qué estados vive un
documento, cuándo se publica en la búsqueda, cuánto tiempo se conserva cada
dato y cómo se deja evidencia de lo ocurrido.

Resuelve las decisiones que DAT-01 dejó pendientes (ver sección 17) y se
aplica a:

- el corpus inicial (`data/corpus/`);
- los documentos cargados por usuarios (`data/documents/`);
- sus metadatos, predicciones y validaciones en SQLite;
- las consultas de búsqueda y los eventos de auditoría;
- los modelos, el índice de búsqueda y los resultados de evaluación.

El sistema es un proyecto académico de despliegue local (ver
`docs/architecture.md`, sección 12). Los periodos y controles de esta política
están dimensionados para ese contexto y se revisarán antes de cualquier
despliegue con varios usuarios.

**Cómo leer este documento.** Cada regla es una exigencia de la política. La
sección 16 indica cuáles ya cumple el código y cuáles están pendientes, para no
confundir lo que se exige con lo que ya existe.

## 2. Principios

Se heredan de ADR-001 y se concretan en las secciones siguientes.

1. **Los originales no se modifican.** Un documento cargado no se edita; se
   reemplaza por una versión nueva.
2. **Clasificar no es validar ni publicar.** La predicción automática, la
   confirmación humana y la publicación son hechos distintos y se registran por
   separado.
3. **El historial no se sobrescribe.** Predicciones y validaciones se agregan,
   nunca se reemplazan.
4. **El índice es derivado.** Siempre se puede reconstruir a partir de la base
   y de los archivos; nunca es la fuente de verdad.
5. **Mínimo dato necesario.** Solo se conserva lo que se necesita y por el
   tiempo que se necesita.
6. **Todo cambio relevante deja rastro.** Quién, qué, cuándo y sobre qué.
7. **Reproducibilidad.** Un resultado de modelo o de evaluación debe poder
   rehacerse con la versión de datos, modelo y configuración que lo produjo.

## 3. Roles y responsabilidades

Los roles describen responsabilidades, no personas. Una misma persona puede
tener varios, salvo la restricción indicada para el Validador.

| Rol | Responsabilidad |
|---|---|
| Responsable de gobernanza | Aprueba esta política, las excepciones y los reentrenamientos. Revisa la política en cada hito. |
| Propietario de contenido | Es responsable del contenido de un departamento (`diseno`, `ingenieria`, `audiovisual`, `calidad`, `operacion`, `negocio`). Decide si un documento se archiva o se elimina. |
| Validador | Confirma o corrige la categoría de un documento. Cuando sea posible, no valida los documentos que él mismo cargó. |
| Administrador técnico | Mantiene la base, los archivos, el índice, los modelos y los respaldos. Ejecuta operaciones de excepción con registro de auditoría. |
| Usuario | Carga documentos, los clasifica y consulta la búsqueda. |

**Estado de implementación.** El código todavía no identifica usuarios ni
aplica roles: `validator_id` y `actor_id` son opcionales y no hay
autenticación. Los roles se harán efectivos con las tareas de seguridad
(SEC-01 a SEC-03). Hasta entonces, el equipo asigna los roles por acuerdo y
los deja anotados en la sección 17.

## 4. Inventario de datos y clasificación

Niveles de sensibilidad:

- **Interno:** contenido de la empresa ficticia; no se publica fuera del proyecto.
- **Restringido:** puede contener información escrita libremente por usuarios
  (consultas, auditoría); acceso limitado y retención corta.
- **Reproducible:** resultados derivados que se versionan junto al código.

| Activo | Ubicación | Sensibilidad | Mutabilidad |
|---|---|---|---|
| Corpus inicial (48 documentos, 6 departamentos × 8) | `data/corpus/` | Interno | Inmutable; de solo lectura en Docker |
| Documentos cargados | `data/documents/<uuid>.txt` | Interno | Inmutable tras la carga (verificado con SHA-256) |
| Metadatos de documentos | tabla `documents` | Interno | Solo cambian el estado y la publicación |
| Predicciones | tabla `classifications` | Interno | Solo se agregan |
| Validaciones humanas | tabla `validations` | Interno | Solo se agregan |
| Versiones de modelo | tabla `model_versions`, `models/classifier/` | Interno | Inmutables |
| Dataset de entrenamiento | `data/training/` | Interno | Derivado del corpus; se regenera |
| Índice de búsqueda | en memoria; `indexes/` reservado | Interno | Derivado; se reconstruye |
| Consultas y resultados | tablas `search_queries`, `search_results` | Restringido | Solo se agregan; se anonimizan (sección 10) |
| Auditoría | tabla `audit_events` | Restringido | Solo se agrega |
| Reportes de evaluación | `data/evaluation/` | Reproducible | Versionados en git |
| Base de datos | `data/db/norte_ludico.sqlite3` | Interno | Fuera de git (`.gitignore`) |

## 5. Ciclo de vida documental

### 5.1 Dos conceptos de "estado"

No deben confundirse:

- **`document_status`**: estado administrativo en el sistema (`pending`,
  `validated`, `rejected`, `archived`). Lo gobierna esta política.
- **`Estado:` del encabezado**: estado editorial que el autor escribe en el
  propio documento (`Vigente`, `Aprobado`, `Borrador`, etc.). Es contenido del
  documento y no se modifica.

### 5.2 Estados administrativos

| Estado | Significado | ¿Se publica en la búsqueda? |
|---|---|---|
| `pending` | Registrado; falta la validación humana de su categoría. | No (ver excepción transitoria en 7.2) |
| `validated` | Un Validador confirmó o corrigió la categoría. | Sí, cuando la publicación se complete (sección 7) |
| `rejected` | Descartado por no ser apto o ser incorrecto. | No |
| `archived` | Retirado de uso; se conserva su historial. | No |

### 5.3 Transiciones permitidas

| De → A | Quién | Condición | Se registra |
|---|---|---|---|
| (nuevo) → `pending` | Usuario | Archivo válido (sección 8.1) | `document.uploaded` |
| `pending` → `validated` | Validador | Existe una validación humana (sección 6) | `validation.recorded` |
| `pending` → `rejected` | Validador | Motivo anotado | `document.rejected` |
| `validated` → `archived` | Propietario de contenido | Motivo anotado | `document.archived` |
| `pending` / `rejected` → `archived` | Propietario de contenido | Motivo anotado | `document.archived` |
| `archived` → `validated` | Administrador técnico | Aprobación del Propietario | `document.restored` |

Cualquier otra transición está prohibida. En particular, un documento
`rejected` no vuelve a `pending`: si se corrige, se carga como un documento
nuevo.

## 6. Validación humana de etiquetas

1. Una validación **confirma** (`confirmed`) o **corrige** (`corrected`) la
   categoría que predijo el modelo. Las etiquetas del corpus inicial usan
   `initial_label`.
2. Cada validación es un registro nuevo en `validations`, con el documento, la
   predicción evaluada (`classification_id`), el departamento validado y quién
   validó. No se edita ni se borra una validación anterior.
3. La **etiqueta vigente** de un documento es la de su validación más reciente;
   si no tiene ninguna, la predicción más reciente se considera **no validada**.
4. La categoría validada debe pertenecer al catálogo de seis departamentos.
5. Si dos validadores discrepan, se registra una nueva validación y prevalece
   la última; el historial permanece.
6. Las validaciones no alimentan el entrenamiento por sí solas (sección 12).

## 7. Publicación e indexación

### 7.1 Regla permanente

Publicar es una acción independiente de clasificar. Un documento solo aparece
en la búsqueda cuando se cumplen **todas** estas condiciones:

1. su `document_status` es `validated`;
2. su archivo existe y su SHA-256 coincide con el registrado;
3. su texto se extrae y no está vacío;
4. su departamento pertenece al catálogo;
5. el índice se actualizó correctamente después del cambio.

Si la actualización del índice falla, el documento no se publica y el error se
registra.

### 7.2 Excepción transitoria

Mientras no exista el flujo de validación humana, los documentos cargados con
una clasificación guardada pueden buscarse en estado `pending`. Es una
excepción con vigencia limitada: termina cuando se implemente la validación
(decisión D-1). Mientras dure, los resultados de esos documentos deben
mostrarse como **no validados**.

### 7.3 Exclusiones

No se publican, aunque tengan clasificación:

- documentos `archived` o `rejected`;
- documentos con archivo faltante o con hash que no coincide;
- documentos sin ninguna clasificación guardada.

### 7.4 Fuente del índice

El índice se construye con el corpus inicial (desde los archivos de
`data/corpus/`) y con los documentos cargados que cumplen 7.1. Para el corpus
inicial no se usa el campo `is_searchable` de la base.

## 8. Calidad de datos y metadatos

### 8.1 Requisitos para cargar un documento

Ya los aplica la API de carga:

- archivo `.txt` en UTF-8, no vacío y de máximo 2 MB;
- nombre de máximo 255 caracteres, sin rutas ni byte nulo;
- el archivo se guarda con el nombre `<uuid>.txt` y no se sobrescribe;
- se registra su SHA-256.

### 8.2 Metadatos del encabezado

Todo documento del corpus inicial tiene `ID`, `Título`, `Tipo de documento`,
`Proyecto`, `Versión`, `Estado` y `Documentos relacionados`; los autores se
indican por **rol**, no por nombre de persona. Los documentos cargados deberían
seguir el mismo encabezado; si faltan campos, el título se toma del nombre del
archivo y el documento se valida con más cuidado.

### 8.3 Duplicados

Un duplicado se detecta por el SHA-256 del contenido, no por el nombre. Un
duplicado exacto se informa al usuario y no se publica una segunda vez.

### 8.4 Corpus inicial

Es un conjunto académico fijo y balanceado. Cualquier cambio (alta, baja o
corrección) exige repetir la preparación de datos, decidir si se reentrena el
modelo y revisar el conjunto de evaluación (sección 12).

## 9. Versionado y obsolescencia

- Un original no se edita. Un cambio genera un documento nuevo con la
  `Versión` incrementada y una referencia al anterior en `Documentos
  relacionados`.
- Cuando la versión nueva se publica, la anterior pasa a `archived` salvo que
  el Propietario indique que sigue vigente.
- Los documentos con `Estado: Borrador` son provisionales: sus resultados
  deben identificarse como tales. Hoy el sistema extrae ese campo pero no lo
  usa, y el borrador `DIS-07` se busca sin marca (decisión D-3).

## 10. Retención y eliminación

Los periodos son una propuesta a confirmar (decisión D-2).

| Dato | Retención | Al terminar |
|---|---|---|
| Documentos originales y su registro | Mientras el documento no esté `archived`, y después mientras dure el proyecto | Eliminación solo por decisión del Propietario (10.2) |
| Predicciones y validaciones | Indefinida | No se borran |
| Versiones de modelo | Indefinida | No se borran |
| Consultas y resultados (`search_queries`, `search_results`) | 90 días con el texto de la consulta | Se anonimiza `query_text` (queda vacío) y se conservan solo métricas |
| Auditoría (`audit_events`) | 365 días | Se archiva fuera de la base; no se edita |
| Reportes de evaluación | Mientras dure el proyecto (en git) | — |

### 10.2 Eliminación

- La eliminación física es excepcional: la decide el Propietario de contenido y
  la ejecuta el Administrador técnico.
- Las claves foráneas `RESTRICT` impiden borrar un documento que tenga
  clasificaciones o validaciones; por eso la baja normal es **archivar**.
- Cuando deba eliminarse el contenido (por ejemplo, por datos personales), se
  borra el archivo y se conserva el registro mínimo (identificador, hash,
  estado, fecha y motivo) para la trazabilidad.
- Un documento eliminado o archivado sale del índice de inmediato.

## 11. Privacidad y confidencialidad

- Los documentos no deben contener datos personales reales. La revisión del
  2026-11-29 buscó correos, teléfonos y direcciones web con expresiones regulares
  simples en `data/corpus/`, `data/documents/` y `data/incoming/` y no encontró
  coincidencias; los autores figuran por rol. No sustituye una revisión humana.
- Si se detecta un dato personal en un documento, se archiva de inmediato, se
  retira del índice y se trata como incidente (sección 15).
- El texto de las consultas puede contener información sensible: es
  **Restringido**, se conserva solo el periodo de la sección 10 y no se
  registra información de red (IP) del usuario.
- Los modelos serializados solo se cargan desde archivos confiables y
  verificados por hash.

## 12. Modelos, índice y evaluación

1. **Versiones de modelo.** Todo modelo se registra en `model_versions` con el
   hash de su artefacto. La API rechaza clasificar si el artefacto no coincide
   con la versión registrada.
2. **Sin entrenamiento automático.** Las predicciones y las validaciones nuevas
   no entran al dataset de entrenamiento por sí solas.
3. **Reentrenar es una operación separada y autorizada.** Requiere: definir el
   conjunto de datos (corpus más validaciones aprobadas), evaluarlo con la misma
   validación cruzada estratificada que el modelo vigente, compararlo contra
   él, y obtener la aprobación del Responsable de gobernanza. Se crea una versión
   nueva; `svm_v1` no se sobrescribe.
4. **Configuración de búsqueda.** Un cambio de `SELECTED_CONFIG` exige volver
   a ejecutar `scripts.optimize_search` y `scripts.certify_search`, y no se
   entrega con dictamen **NO CERTIFICADO**.
5. **Conjunto de evaluación.** Si cambia el corpus, se revisa
   `data/evaluation/`. Los juicios de relevancia los revisa una segunda
   persona. El reporte de certificación registra el hash del conjunto usado.
6. **Antes de cada entrega**, la certificación funcional no debe tener
   controles bloqueantes sin superar.

## 13. Auditoría y trazabilidad

Se registra en `audit_events` (`actor_id`, `action`, `entity_type`,
`entity_id`, `details_json`, `created_at`). El registro solo se agrega: no se
modifica ni se borra, y no guarda contenido de documentos ni datos personales.

Acciones mínimas a registrar:

`document.uploaded`, `classification.saved`, `validation.recorded`,
`document.published`, `document.rejected`, `document.archived`,
`document.restored`, `document.deleted`, `model.registered`, `index.rebuilt`,
`config.changed` e `integrity.failed`.

El estado de implementación de cada acción y la forma de consultar el registro
están en `docs/audit_log.md`.

## 14. Acceso y respaldo

### 14.1 Permisos por rol

| Operación | Usuario | Validador | Propietario | Administrador | Responsable de gobernanza |
|---|:-:|:-:|:-:|:-:|:-:|
| Cargar y clasificar un documento | ✔ | ✔ | ✔ | ✔ | |
| Consultar la búsqueda | ✔ | ✔ | ✔ | ✔ | ✔ |
| Validar o rechazar | | ✔ | | | |
| Archivar | | | ✔ | ✔ | |
| Restaurar un archivado | | | aprueba | ✔ | |
| Eliminar contenido | | | decide | ✔ | |
| Ver auditoría y consultas | | | | ✔ | ✔ |
| Registrar un modelo / reentrenar | | | | ✔ | aprueba |
| Aprobar excepciones | | | | | ✔ |

Son requisitos para la implementación de acceso (SEC-01 a SEC-03).

### 14.2 Respaldo y recuperación

- **Qué:** `data/db/`, `data/documents/`, `models/` y `data/evaluation/`.
- **Cuándo:** antes de cada entrega y después de cambios mayores (frecuencia
  propuesta, decisión D-5).
- **Dónde:** fuera del contenedor y fuera de git para la base y los documentos
  cargados.
- **Verificación:** comparar el SHA-256 de cada archivo respaldado con
  `documents.sha256`.
- **Recuperación:** probar la restauración al menos una vez por entrega.

## 15. Incidentes y excepciones

| Situación | Respuesta |
|---|---|
| El hash de un archivo no coincide con su registro | Se excluye del índice, se registra (`integrity.failed` al clasificar; `index.rebuilt` lista los excluidos) y el Propietario decide restaurarlo desde el respaldo. |
| El hash del modelo no coincide con su versión | Se bloquea la clasificación y se investiga antes de reanudar. |
| Una categoría resulta errónea | Se agrega una validación `corrected`; la predicción original se conserva. |
| Se encuentra un dato personal | Se archiva, se retira del índice, se elimina el contenido si corresponde y se registra el incidente. |
| El índice no refleja la base | Se reconstruye y se registra `index.rebuilt`. |

**Excepciones.** Se piden por escrito, las aprueba el Responsable de gobernanza,
tienen fecha de vencimiento y se anotan en `docs/decisions/`. La excepción de la
sección 7.2 es la única vigente.

## 16. Estado de cumplimiento

Estado al 2026-11-29, según el código revisado. «Control» remite a las pruebas
de la certificación funcional (`data/evaluation/reports/search_certification.md`).

| # | Política | Estado | Evidencia o brecha |
|---|---|---|---|
| 1 | Originales inmutables y verificados con SHA-256 | Implementado | La carga no sobrescribe y registra el hash; se verifica al clasificar y al indexar (IDX-05). |
| 2 | Corpus inicial de solo lectura | Implementado | Volumen `:ro` en `compose.yaml`. |
| 3 | Predicciones y validaciones separadas y sin sobrescribir | Parcial | Esquema listo y cada clasificación es un registro nuevo; no existe flujo que cree validaciones humanas `confirmed`/`corrected` (IDX-08). |
| 4 | Publicar exige estado `validated` | Pendiente | Hoy basta guardar la clasificación (excepción 7.2; IDX-02). |
| 5 | Archivados fuera de la búsqueda | Parcial | La búsqueda lo respeta (IDX-04), pero no hay operación para archivar. |
| 6 | Rechazados fuera de la búsqueda | Pendiente | Un documento `rejected` seguiría apareciendo (IDX-07). |
| 7 | Índice reconstruible y sincronizado | Implementado | Se vacía el caché al guardar la clasificación y el índice se reconstruye desde la base (IDX-02, IDX-03). |
| 8 | Predicciones fuera del entrenamiento | Implementado | La preparación de datos lee solo `data/corpus/`. |
| 9 | Modelo verificado por hash | Implementado | La API devuelve 409 si el artefacto no coincide. |
| 10 | Auditoría | Parcial | Registro de solo escritura que ya emite 6 de las 12 acciones (carga, clasificación, publicación, modelo, índice e integridad). Las otras 6 esperan operaciones que no existen y `actor_id` queda vacío sin autenticación. Ver `docs/audit_log.md`. |
| 11 | Registro y retención de consultas | Pendiente | `/search` no guarda consultas; las tablas no se usan. |
| 12 | Roles y permisos | Pendiente | No hay autenticación. |
| 13 | Eliminación documentada | Pendiente | No existe la operación. |
| 14 | Respaldo y recuperación | Pendiente | Sin procedimiento documentado ni probado. |
| 15 | Documentos cargados fuera de git | Pendiente | `data/documents/` no está en `.gitignore` y ya contiene un documento cargado. |
| 16 | Borradores identificados | Pendiente | El campo `Estado` se extrae y no se usa; `DIS-07` (Borrador) se busca sin marca. |
| 17 | Estado de publicación reflejado en la base | Pendiente | El script de carga inicial registra los 48 documentos del corpus con `is_searchable = 0` aunque sí se buscan. |

## 17. Decisiones pendientes de aprobación

Resuelven lo que DAT-01 dejó abierto:

| DAT-01 pendiente | Dónde se resuelve |
|---|---|
| Estados documentales definitivos | Sección 5 |
| Política de validación y publicación | Secciones 6 y 7 |
| Reglas de eliminación y conservación del historial | Sección 10 |
| Tratamiento de consultas y resultados históricos | Sección 10 |

Decisiones que necesita el equipo:

- [ ] **D-1.** Publicación: mantener la excepción transitoria hasta tener
  validación humana (recomendado), o exigir `validated` desde ya.
- [ ] **D-2.** Confirmar los periodos de retención: 90 días para consultas y
  365 días para auditoría.
- [ ] **D-3.** Borradores: mostrarlos marcados (recomendado) o excluirlos. Si se
  excluyen, el conjunto de evaluación cambia, porque la consulta Q26 depende de
  `DIS-07`.
- [ ] **D-4.** Asignar los roles de la sección 3 a los integrantes.
- [ ] **D-5.** Frecuencia de respaldo (propuesta: antes de cada entrega).
- [ ] **D-6.** Excluir también los documentos `rejected` de la búsqueda
  (cambio pequeño en `load_registered_uploads`).

## 18. Mantenimiento y criterios de aceptación

La política se revisa al cerrar cada hito, cuando cambia el esquema de datos y
antes de cualquier despliegue con más usuarios. Los cambios se anotan en
`docs/decisions/`.

Criterios de aceptación de GOV-01:

- [x] Roles, estados y transiciones definidos.
- [x] Reglas de validación humana y de publicación definidas.
- [x] Retención, eliminación y privacidad definidas.
- [x] Reglas para modelos, índice y evaluación definidas.
- [x] Decisiones pendientes de DAT-01 resueltas.
- [x] Brechas entre la política y el código registradas.
- [ ] Decisiones D-1 a D-6 aprobadas por el equipo.
