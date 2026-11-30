import io
import json
import logging
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DatabaseError
from sqlalchemy.orm import sessionmaker

from app import audit
from app.audit import (
    ACTION_ENTITIES,
    ACTIONS,
    AuditError,
    IMPLEMENTED_ACTIONS,
    TRIGGERS,
    event_to_dict,
    install_triggers,
    installed_triggers,
    list_events,
    purge_expired_events,
    reconcile,
    record_event,
    record_system_event,
    validate_details,
    verify_trail,
)
from app.database.base import Base
from app.database.connection import create_database_engine
from app.database.models import AuditEvent, Document
from scripts import audit_report

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def engine(tmp_path):
    engine = create_database_engine(tmp_path / "audit.sqlite3")
    Base.metadata.create_all(engine)
    install_triggers(engine)
    yield engine
    engine.dispose()


@pytest.fixture()
def sessions(engine):
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def add_event(session, when=None, action="document.uploaded", entity="d1"):
    event = record_event(session, action, "document", entity)
    if when is not None:
        event.created_at = when
    return event


# --- Reglas de un evento ----------------------------------------------------

def test_rejects_unknown_action_and_wrong_entity(sessions):
    with sessions() as session:
        with pytest.raises(AuditError):
            record_event(session, "document.exploded", "document", "x")
        with pytest.raises(AuditError):
            record_event(session, "document.uploaded", "classification", "x")


def test_rejects_invalid_identifiers(sessions):
    with sessions() as session:
        for entity_id in ("", "x" * 37):
            with pytest.raises(AuditError):
                record_event(session, "document.uploaded", "document", entity_id)
        with pytest.raises(AuditError):
            record_event(
                session, "document.uploaded", "document", "x",
                actor_id="a" * 101,
            )


@pytest.mark.parametrize("key", [
    "content", "text", "query", "email", "body", "ip", "password",
    "api_token", "phone_number", "address", "contenido", "Texto",
])
def test_details_reject_keys_that_suggest_content_or_personal_data(key):
    with pytest.raises(AuditError):
        validate_details({key: "valor"})


@pytest.mark.parametrize("details", [
    "no es un diccionario",
    {"a": {"anidado": 1}},
    {"a": [[1]]},
    {"a": "x" * 201},
    {"a": list(range(21))},
    {"a": float("nan")},
    {"a": object()},
    {f"k{i}": 1 for i in range(21)},
    {"a": ["x" * 150] * 20},
])
def test_details_reject_unsafe_shapes(details):
    with pytest.raises(AuditError):
        validate_details(details)


def test_details_accept_simple_data_and_are_stable():
    first = validate_details({"b": 1, "a": ["x", "y"], "c": None, "d": True})
    second = validate_details({"d": True, "c": None, "a": ["x", "y"], "b": 1})

    assert first == second
    assert json.loads(first) == {"a": ["x", "y"], "b": 1, "c": None, "d": True}
    assert validate_details(None) is None


def test_every_action_has_a_valid_entity_catalog():
    assert ACTIONS == set(ACTION_ENTITIES)
    assert IMPLEMENTED_ACTIONS <= ACTIONS
    assert all(ACTION_ENTITIES[a] for a in ACTIONS)


# --- Atomicidad ---------------------------------------------------------------

def test_event_is_saved_with_the_operation_or_not_at_all(sessions):
    with sessions() as session:
        add_event(session, entity="rolled-back")
        session.rollback()

    with sessions() as session:
        add_event(session, entity="kept")
        session.commit()

    with sessions() as session:
        ids = [e.entity_id for e in list_events(session)]

    assert ids == ["kept"]


# --- Solo escritura -----------------------------------------------------------

def test_triggers_are_installed_and_idempotent(engine):
    install_triggers(engine)
    install_triggers(engine)

    assert installed_triggers(engine) == set(TRIGGERS)


def test_events_cannot_be_modified(sessions):
    with sessions() as session:
        event = add_event(session)
        session.commit()
        event_id = event.id

    with sessions() as session:
        with pytest.raises(DatabaseError, match="solo escritura"):
            session.execute(
                text("UPDATE audit_events SET action = 'x' WHERE id = :i"),
                {"i": event_id},
            )


def test_recent_events_cannot_be_deleted(sessions):
    with sessions() as session:
        add_event(session)
        session.commit()

    with sessions() as session:
        with pytest.raises(DatabaseError, match="retencion"):
            session.execute(text("DELETE FROM audit_events"))


def test_expired_events_can_be_deleted(sessions):
    old = datetime.now(timezone.utc) - timedelta(days=400)

    with sessions() as session:
        add_event(session, when=old, entity="old")
        session.commit()

    with sessions() as session:
        session.execute(text("DELETE FROM audit_events"))
        session.commit()
        assert list_events(session) == []


def run_alembic(database, *arguments):
    environment = {**os.environ, "DATABASE_PATH": str(database)}
    return subprocess.run(
        [sys.executable, "-m", "alembic", *arguments],
        cwd=ROOT, env=environment, capture_output=True, text=True,
    )


def trigger_sql(database):
    import sqlite3

    connection = sqlite3.connect(database)
    try:
        return dict(connection.execute(
            "SELECT name, sql FROM sqlite_master WHERE type = 'trigger'"
        ).fetchall())
    finally:
        connection.close()


def test_migration_installs_the_same_triggers_as_the_code(tmp_path):
    migrated = tmp_path / "migrated.sqlite3"
    result = run_alembic(migrated, "upgrade", "head")
    assert result.returncode == 0, result.stderr

    reference = create_database_engine(tmp_path / "reference.sqlite3")
    Base.metadata.create_all(reference)
    install_triggers(reference)
    reference.dispose()

    assert trigger_sql(migrated) == trigger_sql(tmp_path / "reference.sqlite3")
    assert set(trigger_sql(migrated)) == set(TRIGGERS)


def test_migration_downgrade_removes_the_triggers(tmp_path):
    database = tmp_path / "down.sqlite3"
    assert run_alembic(database, "upgrade", "head").returncode == 0

    assert run_alembic(database, "downgrade", "9f32cf587d46").returncode == 0
    assert trigger_sql(database) == {}

    assert run_alembic(database, "upgrade", "head").returncode == 0
    assert set(trigger_sql(database)) == set(TRIGGERS)


# --- Consulta ------------------------------------------------------------------

def test_list_events_filters_and_orders_newest_first(sessions):
    now = datetime.now(timezone.utc)

    with sessions() as session:
        add_event(session, now - timedelta(days=2), "document.uploaded", "a")
        add_event(session, now - timedelta(days=1), "document.published", "a")
        add_event(session, now, "document.uploaded", "b")
        session.commit()

    with sessions() as session:
        every = list_events(session)
        only_a = list_events(session, entity_id="a")
        uploads = list_events(session, action="document.uploaded")
        recent = list_events(session, since=now - timedelta(hours=12))
        page = list_events(session, limit=1, offset=1)

    assert [e.entity_id for e in every] == ["b", "a", "a"]
    assert [e.action for e in only_a] == ["document.published", "document.uploaded"]
    assert len(uploads) == 2
    assert [e.entity_id for e in recent] == ["b"]
    assert [e.action for e in page] == ["document.published"]


def test_event_to_dict_is_json_ready(sessions):
    with sessions() as session:
        record_event(
            session, "document.uploaded", "document", "d1",
            actor_id="system", details={"size_bytes": 10},
        )
        session.commit()
        data = event_to_dict(list_events(session)[0])

    assert data["details"] == {"size_bytes": 10}
    assert data["actor_id"] == "system"
    assert data["created_at"].endswith("+00:00")
    json.dumps(data)


# --- Verificación --------------------------------------------------------------

def test_verify_trail_passes_on_a_healthy_log(sessions):
    with sessions() as session:
        record_event(
            session, "document.uploaded", "document", "d1",
            details={"sha256": "abc"},
        )
        session.commit()
        assert verify_trail(session) == []


def test_verify_trail_reports_missing_triggers(sessions, engine):
    with engine.begin() as connection:
        connection.exec_driver_sql("DROP TRIGGER audit_events_no_update")

    with sessions() as session:
        problems = verify_trail(session)

    assert any("audit_events_no_update" in p for p in problems)


def test_verify_trail_reports_tampered_events(sessions):
    future = datetime.now(timezone.utc) + timedelta(days=3)

    with sessions() as session:
        session.add_all([
            AuditEvent(action="document.exploded", entity_type="document", entity_id="a"),
            AuditEvent(action="document.uploaded", entity_type="classification", entity_id="b"),
            AuditEvent(action="document.uploaded", entity_type="document", entity_id="c",
                       details_json='{"content": "texto del documento"}'),
            AuditEvent(action="document.uploaded", entity_type="document", entity_id="d",
                       details_json="no es json"),
            AuditEvent(action="document.uploaded", entity_type="document", entity_id="e",
                       created_at=future),
        ])
        session.commit()
        problems = verify_trail(session)

    assert len(problems) == 5


# --- Conciliación --------------------------------------------------------------

def make_document(session, document_id, created=None, searchable=1):
    document = Document(
        id=document_id, original_filename=f"{document_id}.txt", title="t",
        source="user_upload", source_key=document_id,
        storage_path=f"data/documents/{document_id}.txt", sha256="0" * 64,
        document_status="pending", is_searchable=searchable,
    )
    if created is not None:
        document.created_at = created
    session.add(document)
    return document


def test_reconcile_finds_records_without_events(sessions):
    with sessions() as session:
        make_document(session, "with-events")
        make_document(session, "without-events")
        record_event(session, "document.uploaded", "document", "with-events")
        record_event(session, "document.published", "document", "with-events")
        record_event(session, "document.uploaded", "document", "ghost")
        session.commit()

        result = reconcile(session)

    assert result["uploads_without_event"] == ["without-events"]
    assert result["published_without_event"] == ["without-events"]
    assert result["classifications_without_event"] == []
    assert result["events_for_missing_entities"] == ["ghost"]


def test_reconcile_can_ignore_records_created_before_auditing(sessions):
    long_ago = datetime.now(timezone.utc) - timedelta(days=30)

    with sessions() as session:
        make_document(session, "legacy", created=long_ago)
        session.commit()

        everything = reconcile(session)
        since_activation = reconcile(
            session, since=datetime.now(timezone.utc) - timedelta(days=1)
        )

    assert everything["uploads_without_event"] == ["legacy"]
    assert since_activation["uploads_without_event"] == []


# --- Retención -----------------------------------------------------------------

def test_purge_exports_then_deletes_only_expired_events(sessions, tmp_path):
    old = datetime.now(timezone.utc) - timedelta(days=400)

    with sessions() as session:
        add_event(session, when=old, entity="old-1")
        add_event(session, when=old + timedelta(days=1), entity="old-2")
        add_event(session, entity="recent")
        session.commit()

    with sessions() as session:
        outcome = purge_expired_events(session, tmp_path / "archive")

    archive = Path(outcome["archive"])
    lines = archive.read_text(encoding="utf-8").splitlines()
    checksum = (tmp_path / "archive" / f"{archive.name}.sha256").read_text()

    assert outcome["purged"] == 2
    assert [json.loads(l)["entity_id"] for l in lines] == ["old-1", "old-2"]
    assert outcome["sha256"] in checksum

    with sessions() as session:
        assert [e.entity_id for e in list_events(session)] == ["recent"]


def test_purge_without_expired_events_does_nothing(sessions, tmp_path):
    with sessions() as session:
        add_event(session)
        session.commit()
        outcome = purge_expired_events(session, tmp_path / "archive")

    assert outcome == {"purged": 0, "archive": None, "sha256": None}
    assert not (tmp_path / "archive").exists()


def test_purge_deletes_nothing_if_the_export_fails(sessions, tmp_path):
    old = datetime.now(timezone.utc) - timedelta(days=400)
    blocked = tmp_path / "not-a-directory"
    blocked.write_text("x")

    with sessions() as session:
        add_event(session, when=old)
        session.commit()

    with sessions() as session:
        with pytest.raises(OSError):
            purge_expired_events(session, blocked)

    with sessions() as session:
        assert len(list_events(session)) == 1


# --- Mejor esfuerzo ---------------------------------------------------------------

def test_system_event_failures_never_break_the_caller(caplog):
    def broken_factory():
        raise RuntimeError("base no disponible")

    with caplog.at_level(logging.WARNING, logger="app.audit"):
        saved = record_system_event(
            broken_factory, "index.rebuilt", "search_index", "search_index"
        )

    assert saved is False
    assert "No se pudo registrar el evento index.rebuilt" in caplog.text


def test_system_event_is_attributed_to_the_system(sessions):
    assert record_system_event(
        sessions, "index.rebuilt", "search_index", "search_index",
        details={"documents_total": 48},
    )

    with sessions() as session:
        event = list_events(session)[0]

    assert event.actor_id == "system"


# --- Línea de comandos --------------------------------------------------------------

def cli(sessions, *arguments):
    out = io.StringIO()
    code = audit_report.main(list(arguments), session_factory=sessions, out=out)
    return code, out.getvalue()


def test_cli_list_and_json(sessions):
    with sessions() as session:
        record_event(
            session, "document.uploaded", "document", "d1",
            details={"size_bytes": 5},
        )
        session.commit()

    code, text_output = cli(sessions, "list")
    _, json_output = cli(sessions, "list", "--json", "--action", "document.uploaded")

    assert code == 0
    assert "document.uploaded | document:d1 | sin identificar" in text_output
    assert "1 evento(s)." in text_output
    assert json.loads(json_output.splitlines()[0])["entity_id"] == "d1"


def test_cli_verify_and_reconcile_use_exit_codes(sessions, engine):
    assert cli(sessions, "verify")[0] == 0

    with sessions() as session:
        make_document(session, "orphan")
        session.commit()

    code, output = cli(sessions, "reconcile")
    assert code == 1 and "uploads_without_event: 1" in output
    assert cli(sessions, "reconcile", "--since", "2099-01-01")[0] == 0

    with engine.begin() as connection:
        connection.exec_driver_sql("DROP TRIGGER audit_events_no_early_delete")
    code, output = cli(sessions, "verify")
    assert code == 1 and "audit_events_no_early_delete" in output


def test_cli_purge(sessions, tmp_path):
    old = datetime.now(timezone.utc) - timedelta(days=400)

    with sessions() as session:
        add_event(session, when=old)
        session.commit()

    code, output = cli(sessions, "purge", "--archive-dir", str(tmp_path / "out"))

    assert code == 0 and "1 evento(s) exportados" in output
    assert len(list((tmp_path / "out").glob("*.jsonl"))) == 1


# --- Catálogo frente al código y a la documentación ------------------------------------

def python_sources():
    for path in (ROOT / "app").rglob("*.py"):
        if path.name != "audit.py":
            yield path.read_text(encoding="utf-8")


def test_implemented_actions_are_emitted_and_reserved_ones_are_not():
    sources = "\n".join(python_sources())

    for action in ACTIONS:
        emitted = f'"{action}"' in sources
        if action in IMPLEMENTED_ACTIONS:
            assert emitted, f"{action} figura como implementada pero no se emite"
        else:
            assert not emitted, (
                f"{action} ya se emite: agrégala a IMPLEMENTED_ACTIONS "
                "y actualiza docs/audit_log.md"
            )


def test_audit_documentation_matches_the_catalog():
    import re

    body = (ROOT / "docs" / "audit_log.md").read_text(encoding="utf-8")
    rows = dict(re.findall(
        r"^\| `([a-z_]+\.[a-z_]+)` \|.*\| (Implementada|Reservada) \|$",
        body, re.MULTILINE,
    ))

    assert set(rows) == ACTIONS
    for action, status in rows.items():
        assert (status == "Implementada") == (action in IMPLEMENTED_ACTIONS)
