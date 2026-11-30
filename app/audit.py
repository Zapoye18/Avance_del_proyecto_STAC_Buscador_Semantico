"""
Registro de auditoría (GOV-02).

Implementa la sección 13 de la política de gobernanza
(``docs/data_governance.md``) sobre la tabla ``audit_events``:

- Cada evento dice quién (``actor_id``), qué (``action``), sobre qué
  (``entity_type`` y ``entity_id``) y cuándo (``created_at``).
- El registro es de solo escritura: dos triggers de SQLite impiden
  modificar eventos y borrar los que están dentro del periodo de
  retención.
- Los eventos de una operación se guardan en la misma transacción que la
  operación, de modo que no puede existir uno sin el otro.
- ``details`` solo admite datos pequeños y planos; se rechazan claves
  que sugieran contenido de documentos o datos personales.
- ``actor_id`` es ``None`` mientras el sistema no autentique usuarios
  (SEC-01 a SEC-03) y ``"system"`` para acciones automáticas.
"""

import hashlib
import json
import logging
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import Session

from app.database.models import AuditEvent, Classification, Document

logger = logging.getLogger("app.audit")

AUDIT_RETENTION_DAYS = 365
ACTOR_SYSTEM = "system"

# Acción -> tipos de entidad permitidos.
ACTION_ENTITIES = {
    "document.uploaded": {"document"},
    "classification.saved": {"classification"},
    "validation.recorded": {"validation"},
    "document.published": {"document"},
    "document.rejected": {"document"},
    "document.archived": {"document"},
    "document.restored": {"document"},
    "document.deleted": {"document"},
    "model.registered": {"model_version"},
    "index.rebuilt": {"search_index"},
    "config.changed": {"search_config"},
    "integrity.failed": {"document", "model_version"},
}
ACTIONS = frozenset(ACTION_ENTITIES)

# Acciones que el código ya emite. El resto está reservado para las
# operaciones que todavía no existen (validación, rechazo, archivo,
# restauración, eliminación y cambio de configuración).
IMPLEMENTED_ACTIONS = frozenset({
    "document.uploaded",
    "classification.saved",
    "document.published",
    "model.registered",
    "index.rebuilt",
    "integrity.failed",
})

# ---------------------------------------------------------------------------
# Validación de detalles
# ---------------------------------------------------------------------------

FORBIDDEN_KEYS = frozenset({
    "ip", "query", "consulta", "contenido", "texto",
})
FORBIDDEN_KEY_PARTS = (
    "content", "text", "body", "password", "secret", "token",
    "email", "phone", "address",
)
MAX_DETAILS_KEYS = 20
MAX_VALUE_LENGTH = 200
MAX_LIST_ITEMS = 20
MAX_DETAILS_JSON = 2000
MAX_ACTOR_LENGTH = 100
MAX_ENTITY_ID_LENGTH = 36


class AuditError(ValueError):
    """El evento no cumple las reglas del registro de auditoría."""


def _check_scalar(key, value):
    if isinstance(value, bool) or value is None:
        return

    if isinstance(value, int):
        return

    if isinstance(value, float):
        if not math.isfinite(value):
            raise AuditError(f"'{key}': número no finito.")
        return

    if isinstance(value, str):
        if len(value) > MAX_VALUE_LENGTH:
            raise AuditError(
                f"'{key}': texto de más de {MAX_VALUE_LENGTH} caracteres."
            )
        return

    raise AuditError(
        f"'{key}': solo se admiten valores simples o listas de ellos."
    )


def validate_details(details):
    """Devuelve el JSON de ``details`` o lanza ``AuditError``."""
    if details is None:
        return None

    if not isinstance(details, dict):
        raise AuditError("details debe ser un diccionario.")

    if len(details) > MAX_DETAILS_KEYS:
        raise AuditError(f"details admite hasta {MAX_DETAILS_KEYS} claves.")

    for key, value in details.items():
        if not isinstance(key, str) or not key:
            raise AuditError("Las claves de details deben ser texto.")

        lowered = key.lower()
        if lowered in FORBIDDEN_KEYS or any(
            part in lowered for part in FORBIDDEN_KEY_PARTS
        ):
            raise AuditError(
                f"'{key}': el nombre sugiere contenido o datos personales."
            )

        if isinstance(value, (list, tuple)):
            if len(value) > MAX_LIST_ITEMS:
                raise AuditError(
                    f"'{key}': admite hasta {MAX_LIST_ITEMS} elementos."
                )
            for item in value:
                if isinstance(item, (list, tuple, dict)):
                    raise AuditError(f"'{key}': no se admiten listas anidadas.")
                _check_scalar(key, item)
        else:
            _check_scalar(key, value)

    encoded = json.dumps(
        details, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )

    if len(encoded) > MAX_DETAILS_JSON:
        raise AuditError(
            f"details supera los {MAX_DETAILS_JSON} caracteres."
        )

    return encoded


# ---------------------------------------------------------------------------
# Alta de eventos
# ---------------------------------------------------------------------------

def record_event(
    session,
    action,
    entity_type,
    entity_id,
    *,
    actor_id=None,
    details=None,
):
    """
    Agrega un evento a la sesión sin confirmarla.

    Quien llama confirma la transacción junto con la operación auditada;
    si esa operación se revierte, el evento también.
    """
    if action not in ACTIONS:
        raise AuditError(f"Acción desconocida: {action!r}.")

    if entity_type not in ACTION_ENTITIES[action]:
        raise AuditError(
            f"La acción {action} no aplica a la entidad {entity_type!r}."
        )

    entity_id = str(entity_id)
    if not 1 <= len(entity_id) <= MAX_ENTITY_ID_LENGTH:
        raise AuditError("entity_id debe tener entre 1 y 36 caracteres.")

    if actor_id is not None and not 1 <= len(actor_id) <= MAX_ACTOR_LENGTH:
        raise AuditError("actor_id debe tener entre 1 y 100 caracteres.")

    event = AuditEvent(
        actor_id=actor_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        details_json=validate_details(details),
    )
    session.add(event)

    return event


def record_system_event(
    session_factory,
    action,
    entity_type,
    entity_id,
    *,
    details=None,
):
    """
    Registra un evento automático en su propia transacción.

    Es de mejor esfuerzo: un fallo del registro se informa en el log pero
    no interrumpe la operación del sistema que lo originó.
    """
    try:
        with session_factory() as session:
            record_event(
                session, action, entity_type, entity_id,
                actor_id=ACTOR_SYSTEM, details=details,
            )
            session.commit()
        return True
    except Exception:  # noqa: BLE001 - nunca debe romper la operación
        logger.warning(
            "No se pudo registrar el evento %s", action, exc_info=True
        )
        return False


def fingerprint(data):
    """Huella corta y estable de un diccionario de configuración."""
    encoded = json.dumps(data, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------------------
# Consulta
# ---------------------------------------------------------------------------

def _naive_utc(value):
    if value is None:
        return None
    if value.tzinfo is not None:
        value = value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def list_events(
    session,
    *,
    action=None,
    entity_type=None,
    entity_id=None,
    since=None,
    until=None,
    limit=100,
    offset=0,
):
    """Eventos del más reciente al más antiguo."""
    statement = select(AuditEvent)

    if action:
        statement = statement.where(AuditEvent.action == action)
    if entity_type:
        statement = statement.where(AuditEvent.entity_type == entity_type)
    if entity_id:
        statement = statement.where(AuditEvent.entity_id == entity_id)
    if since is not None:
        statement = statement.where(AuditEvent.created_at >= _naive_utc(since))
    if until is not None:
        statement = statement.where(AuditEvent.created_at < _naive_utc(until))

    statement = (
        statement
        .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
        .limit(limit)
        .offset(offset)
    )

    return list(session.scalars(statement))


def event_to_dict(event):
    created = event.created_at
    if created is not None:
        created = created.replace(tzinfo=timezone.utc).isoformat()

    return {
        "id": event.id,
        "created_at": created,
        "actor_id": event.actor_id,
        "action": event.action,
        "entity_type": event.entity_type,
        "entity_id": event.entity_id,
        "details": (
            json.loads(event.details_json) if event.details_json else None
        ),
    }


# ---------------------------------------------------------------------------
# Solo escritura (triggers de SQLite)
# ---------------------------------------------------------------------------

TRIGGERS = {
    "audit_events_no_update": (
        "CREATE TRIGGER IF NOT EXISTS audit_events_no_update "
        "BEFORE UPDATE ON audit_events "
        "BEGIN "
        "SELECT RAISE(ABORT, "
        "'audit_events es de solo escritura: no se permiten "
        "modificaciones'); "
        "END"
    ),
    "audit_events_no_early_delete": (
        "CREATE TRIGGER IF NOT EXISTS audit_events_no_early_delete "
        "BEFORE DELETE ON audit_events "
        f"WHEN OLD.created_at > datetime('now', "
        f"'-{AUDIT_RETENTION_DAYS} days') "
        "BEGIN "
        "SELECT RAISE(ABORT, "
        "'audit_events: no se pueden borrar eventos dentro del "
        "periodo de retencion'); "
        "END"
    ),
}


def _run(bind, statement):
    if isinstance(bind, Engine):
        with bind.begin() as connection:
            return _run(connection, statement)

    return bind.exec_driver_sql(statement)


def install_triggers(bind):
    """Crea los triggers (idempotente). ``bind``: Engine o Connection."""
    for statement in TRIGGERS.values():
        _run(bind, statement)


def installed_triggers(bind):
    """Nombres de los triggers de auditoría presentes en la base."""
    if isinstance(bind, Engine):
        with bind.connect() as connection:
            return installed_triggers(connection)

    rows = bind.exec_driver_sql(
        "SELECT name FROM sqlite_master "
        "WHERE type = 'trigger' AND tbl_name = 'audit_events'"
    ).fetchall()

    return {row[0] for row in rows}


# ---------------------------------------------------------------------------
# Verificación y conciliación
# ---------------------------------------------------------------------------

def verify_trail(session):
    """
    Revisa la integridad del registro. Devuelve la lista de problemas
    (vacía si todo está bien).
    """
    problems = []

    missing = set(TRIGGERS) - installed_triggers(session.connection())
    for name in sorted(missing):
        problems.append(f"Falta el trigger {name}: el registro no es de solo escritura.")

    limit = _naive_utc(datetime.now(timezone.utc)) + timedelta(minutes=5)

    for event in session.scalars(select(AuditEvent)):
        label = f"evento {event.id}"

        if event.action not in ACTIONS:
            problems.append(f"{label}: acción desconocida {event.action!r}.")
        elif event.entity_type not in ACTION_ENTITIES[event.action]:
            problems.append(
                f"{label}: {event.action} no aplica a {event.entity_type!r}."
            )

        if event.details_json:
            try:
                parsed = json.loads(event.details_json)
                validate_details(parsed)
            except (ValueError, TypeError) as error:
                problems.append(f"{label}: details inválido ({error}).")

        if event.created_at is None or event.created_at > limit:
            problems.append(f"{label}: fecha ausente o en el futuro.")

    return problems


def reconcile(session, *, since=None):
    """
    Compara las tablas operativas con el registro de auditoría.

    Devuelve, por tipo de discrepancia, los identificadores afectados.
    ``since`` ignora los registros anteriores a esa fecha (por ejemplo,
    los creados antes de activar la auditoría).
    """
    since = _naive_utc(since)

    def ids(action):
        return set(session.scalars(
            select(AuditEvent.entity_id).where(AuditEvent.action == action)
        ))

    def recent(model):
        statement = select(model)
        if since is not None:
            statement = statement.where(model.created_at >= since)
        return list(session.scalars(statement))

    uploaded = ids("document.uploaded")
    published = ids("document.published")
    classified = ids("classification.saved")

    uploads = [
        d for d in recent(Document) if d.source == "user_upload"
    ]

    result = {
        "uploads_without_event": sorted(
            d.id for d in uploads if d.id not in uploaded
        ),
        "published_without_event": sorted(
            d.id for d in uploads
            if d.is_searchable == 1 and d.id not in published
        ),
        "classifications_without_event": sorted(
            c.id for c in recent(Classification) if c.id not in classified
        ),
    }

    document_ids = set(session.scalars(select(Document.id)))
    classification_ids = set(session.scalars(select(Classification.id)))

    result["events_for_missing_entities"] = sorted(
        (uploaded | published) - document_ids
        | (classified - classification_ids)
    )

    return result


# ---------------------------------------------------------------------------
# Retención
# ---------------------------------------------------------------------------

def purge_expired_events(
    session,
    archive_dir,
    *,
    retention_days=AUDIT_RETENTION_DAYS,
    now=None,
):
    """
    Exporta a un archivo JSONL (con su SHA-256) y borra los eventos que
    superan el periodo de retención. No borra nada si la exportación no
    se pudo verificar.
    """
    now = now or datetime.now(timezone.utc)
    cutoff = _naive_utc(now - timedelta(days=retention_days))

    expired = list(session.scalars(
        select(AuditEvent)
        .where(AuditEvent.created_at < cutoff)
        .order_by(AuditEvent.created_at, AuditEvent.id)
    ))

    if not expired:
        return {"purged": 0, "archive": None, "sha256": None}

    archive_dir = Path(archive_dir)
    archive_dir.mkdir(parents=True, exist_ok=True)

    name = f"audit_events_{now.astimezone(timezone.utc):%Y%m%dT%H%M%SZ}.jsonl"
    archive = archive_dir / name

    payload = (
        "\n".join(
            json.dumps(event_to_dict(e), ensure_ascii=False, sort_keys=True)
            for e in expired
        )
        + "\n"
    ).encode("utf-8")
    digest = hashlib.sha256(payload).hexdigest()

    archive.write_bytes(payload)
    (archive_dir / f"{name}.sha256").write_text(
        f"{digest}  {name}\n", encoding="utf-8"
    )

    if hashlib.sha256(archive.read_bytes()).hexdigest() != digest:
        raise AuditError("La exportación no se pudo verificar; no se borró nada.")

    session.execute(
        delete(AuditEvent).where(AuditEvent.id.in_([e.id for e in expired]))
    )
    session.commit()

    return {"purged": len(expired), "archive": str(archive), "sha256": digest}
