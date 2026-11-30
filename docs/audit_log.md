# Registro de auditoría (GOV-02)

**Dependencias:** DAT-02 (base de datos), GOV-01 (política)  
**Estado:** Implementado; las operaciones que aún no existen quedan reservadas

Implementa la sección 13 de `docs/data_governance.md` sobre la tabla
`audit_events`. Código: `app/audit.py`. Consulta y mantenimiento:
`scripts/audit_report.py`.

## Qué se registra

| Acción | Se emite cuando | Entidad | Detalles | Estado |
|---|---|---|---|---|
| `document.uploaded` | Se carga un documento. | `document` | `sha256`, `size_bytes`, `source` | Implementada |
| `classification.saved` | Se guarda una clasificación. | `classification` | `document_id`, `model`, `predicted_department` | Implementada |
| `document.published` | Un documento pasa a ser buscable (excepción transitoria 7.2). | `document` | `reason`, `document_status` | Implementada |
| `model.registered` | Se registra una versión de modelo. | `model_version` | `model`, `algorithm`, `artifact_sha256` | Implementada |
| `index.rebuilt` | Se reconstruye el índice de la API. | `search_index` | conteos, `excluded_detail`, `config_sha256` | Implementada |
| `integrity.failed` | Falla una verificación de hash (archivo o modelo). | `document` o `model_version` | `check`, `operation` o `model` | Implementada |
| `validation.recorded` | Un Validador confirma o corrige una categoría. | `validation` | — | Reservada |
| `document.rejected` | Se rechaza un documento. | `document` | — | Reservada |
| `document.archived` | Se archiva un documento. | `document` | — | Reservada |
| `document.restored` | Se restaura un documento archivado. | `document` | — | Reservada |
| `document.deleted` | Se elimina el contenido de un documento. | `document` | — | Reservada |
| `config.changed` | Cambia la configuración de búsqueda. | `search_config` | — | Reservada |

Las acciones **reservadas** pertenecen al catálogo de GOV-01 pero todavía no
existe la operación que las produciría (validación, rechazo, archivo,
restauración, eliminación y cambio de configuración). Cuando se implementen,
deberán llamar a `record_event` y pasar a *Implementada*; una prueba avisa si
el código y esta tabla se desalinean.

`integrity.failed` es una acción adicional a la lista mínima de GOV-01 (ver
sección 13 de la política y la fila de incidentes de la sección 15).

## Campos

`id`, `created_at` (UTC), `actor_id`, `action`, `entity_type`, `entity_id` y
`details_json`.

- `actor_id` es `NULL` en las acciones de usuarios mientras el sistema no
  autentique personas (SEC-01 a SEC-03) y `system` en las automáticas.
- `details` solo admite valores simples o listas de ellos (hasta 20 claves,
  textos de hasta 200 caracteres, 2 000 caracteres en total). Se rechazan claves
  cuyo nombre sugiera contenido o datos personales (`content`, `text`, `query`,
  `email`, `phone`, `address`, `token`, `password`, `ip`, etc.). No se guarda el
  nombre del archivo ni el texto de las consultas.

## Garantías

1. **Solo escritura.** Dos triggers de SQLite impiden `UPDATE` sobre cualquier
   evento y `DELETE` de los que tienen menos de 365 días. Los crea la
   migración `c3a7e1f94b20`; ejecute `alembic upgrade head`.
2. **Misma transacción.** Los eventos de carga, clasificación y publicación se
   guardan junto con la operación: si ésta se revierte, el evento también.
3. **Fallos de integridad.** Se registran en su propia transacción, porque la
   operación que los provoca termina con error.
4. **Mejor esfuerzo en el índice.** `index.rebuilt` es automático; si no se
   puede guardar, se avisa en el log (`app.audit`) y la búsqueda continúa.
5. **Verificable.** `verify` comprueba los triggers y la validez de cada
   evento; `reconcile` busca registros sin su evento.

## Consulta y mantenimiento

```powershell
docker compose run --rm api python -m scripts.audit_report list --limit 20
docker compose run --rm api python -m scripts.audit_report list --entity-id <uuid>
docker compose run --rm api python -m scripts.audit_report verify
docker compose run --rm api python -m scripts.audit_report reconcile --since 2026-11-29
docker compose run --rm api python -m scripts.audit_report purge --archive-dir data/audit_archive
```

No hay un endpoint HTTP de auditoría a propósito: los eventos son información
*Restringida* y la API todavía no autentica usuarios.

## Retención

Pasados 365 días, `purge` exporta los eventos a un archivo `.jsonl` con su
SHA-256 y solo después los borra; si la exportación falla, no borra nada. El
periodo está fijado en el trigger de borrado: cambiarlo (decisión D-2 de
GOV-01) exige una migración nueva.

## Limitaciones

- Sin autenticación no se sabe quién actuó (`actor_id` vacío en acciones de
  usuarios).
- Quien tenga acceso al archivo SQLite puede quitar los triggers. `verify`
  lo detecta, pero no lo impide; una evidencia a prueba de manipulación
  requeriría una cadena de hashes o una copia en otro sistema.
- Los registros creados antes de activar la auditoría no tienen eventos; use
  `reconcile --since` para ignorarlos. La carga inicial del corpus
  (`scripts/seed_initial_corpus.py`) tampoco genera eventos.
- `POST /search` no se audita: el registro de consultas es otro punto de
  GOV-01 (secciones 10 y 11) todavía pendiente.
