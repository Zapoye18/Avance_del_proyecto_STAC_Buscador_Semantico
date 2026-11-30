import json

import pytest
from sqlalchemy import select

from app.audit import (
    fingerprint,
    install_triggers,
    list_events,
    reconcile,
    verify_trail,
)
from app.certification import PROBE_QUERY, PROBE_TEXT, Sandbox
from app.database.models import AuditEvent, ModelVersion
from app.search import SELECTED_CONFIG, build_search_index
from app.search_api import get_search_index

FILENAME = "zafiro.txt"


@pytest.fixture()
def box():
    with Sandbox() as sandbox:
        install_triggers(sandbox.engine)
        yield sandbox


def events(box, **filters):
    with box.sessions() as session:
        return list(reversed(list_events(session, limit=500, **filters)))


def actions(box, **filters):
    return [e.action for e in events(box, **filters)]


def upload_and_classify(box):
    document = box.upload(FILENAME, PROBE_TEXT)
    response = box.classify(document["id"])
    assert response.status_code == 201, response.text
    return document["id"], response.json()


# --- Carga ------------------------------------------------------------------------

def test_upload_records_one_event_with_integrity_data_only(box):
    document = box.upload(FILENAME, PROBE_TEXT)

    [event] = events(box)
    details = json.loads(event.details_json)

    assert event.action == "document.uploaded"
    assert event.entity_type == "document"
    assert event.entity_id == document["id"]
    assert event.actor_id is None
    assert details == {
        "sha256": document["sha256"],
        "size_bytes": len(PROBE_TEXT.encode("utf-8")),
        "source": "user_upload",
    }
    # Ni el nombre del archivo ni el contenido llegan al registro.
    assert FILENAME not in event.details_json
    assert "zafiro" not in event.details_json.lower()


@pytest.mark.parametrize("content, status", [
    (b"", 400),
    (b"\xff\xfe\x00\x80 no es utf-8", 422),
])
def test_rejected_uploads_leave_no_event(box, content, status):
    response = box.client.post(
        "/registry/documents",
        files={"file": (FILENAME, content, "text/plain")},
    )

    assert response.status_code == status
    assert actions(box) == []


# --- Clasificación y publicación ------------------------------------------------------

def test_classification_records_model_prediction_and_publication(box):
    document_id, saved = upload_and_classify(box)

    assert actions(box) == [
        "document.uploaded",
        "model.registered",
        "classification.saved",
        "document.published",
    ]

    [saved_event] = events(box, action="classification.saved")
    details = json.loads(saved_event.details_json)

    assert saved_event.entity_id == saved["classification_id"]
    assert details == {
        "document_id": document_id,
        "model": "svm_v1",
        "predicted_department": saved["predicted_department"],
    }

    [published] = events(box, action="document.published")
    assert published.entity_id == document_id
    assert json.loads(published.details_json) == {
        "reason": "transitional_exception",
        "document_status": "pending",
    }

    [model] = events(box, action="model.registered")
    with box.sessions() as session:
        version = session.scalar(select(ModelVersion))
    assert model.entity_id == version.id
    assert json.loads(model.details_json)["artifact_sha256"] == version.artifact_sha256


def test_second_classification_is_audited_but_not_republished(box):
    document_id, _ = upload_and_classify(box)
    assert box.classify(document_id).status_code == 201

    assert actions(box).count("classification.saved") == 2
    assert actions(box).count("document.published") == 1
    assert actions(box).count("model.registered") == 1


def test_failed_classification_of_a_missing_document_leaves_no_event(box):
    response = box.classify("00000000-0000-4000-8000-000000000000")

    assert response.status_code == 404
    assert actions(box) == []


# --- Fallos de integridad ---------------------------------------------------------------

def test_tampered_file_is_recorded_as_an_integrity_failure(box):
    document = box.upload(FILENAME, PROBE_TEXT)
    path = box.physical_path(document["id"])
    path.write_bytes(path.read_bytes() + b" alterado")

    response = box.classify(document["id"])

    assert response.status_code == 409
    [failure] = events(box, action="integrity.failed")
    assert failure.entity_type == "document"
    assert failure.entity_id == document["id"]
    assert json.loads(failure.details_json) == {
        "check": "document_sha256",
        "operation": "classify",
    }
    assert "classification.saved" not in actions(box)
    assert "document.published" not in actions(box)


def test_model_artifact_mismatch_is_recorded_and_nothing_else(box):
    document_id, _ = upload_and_classify(box)
    before = len(events(box))

    with box.sessions() as session:
        version = session.scalar(select(ModelVersion))
        version.artifact_sha256 = "0" * 64
        session.commit()
        version_id = version.id

    response = box.classify(document_id)

    assert response.status_code == 409
    new = events(box)[before:]
    assert [e.action for e in new] == ["integrity.failed"]
    assert new[0].entity_type == "model_version"
    assert new[0].entity_id == version_id
    assert json.loads(new[0].details_json)["check"] == "model_artifact_sha256"


# --- Índice -------------------------------------------------------------------------------

def test_index_rebuild_records_counts_and_configuration(box):
    upload_and_classify(box)
    box.restart()

    assert box.search(PROBE_QUERY).status_code == 200

    [rebuilt] = events(box, action="index.rebuilt")
    details = json.loads(rebuilt.details_json)

    assert rebuilt.actor_id == "system"
    assert rebuilt.entity_id == "search_index"
    assert details["corpus"] == 48
    assert details["registered"] == 1
    assert details["documents_total"] == 49
    assert details["excluded"] == 0
    assert details["config_sha256"] == fingerprint(SELECTED_CONFIG.to_dict())


def test_excluded_documents_are_listed_in_the_rebuild_event(box):
    document_id, _ = upload_and_classify(box)
    path = box.physical_path(document_id)
    path.write_bytes(path.read_bytes() + b" alterado")
    box.restart()

    assert box.search(PROBE_QUERY).status_code == 200

    [rebuilt] = events(box, action="index.rebuilt")
    details = json.loads(rebuilt.details_json)

    assert details["registered"] == 0
    assert details["excluded"] == 1
    assert details["excluded_detail"] == [f"hash_mismatch:{document_id[:8]}"]


def test_corpus_only_index_writes_nothing(box):
    build_search_index()

    assert actions(box) == []


def test_a_failing_audit_never_breaks_search(box, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("auditoría caída")

    monkeypatch.setattr("app.audit.record_event", broken)
    box.restart()

    assert box.search("matchmaking").status_code == 200
    assert actions(box) == []


# --- Coherencia del conjunto ----------------------------------------------------------------

def test_full_flow_is_verifiable_and_reconciled(box):
    upload_and_classify(box)
    box.restart()
    box.search(PROBE_QUERY)

    with box.sessions() as session:
        assert verify_trail(session) == []
        result = reconcile(session)

    assert all(ids == [] for ids in result.values())


def test_reconcile_detects_events_removed_behind_the_applications_back(box):
    document_id, _ = upload_and_classify(box)

    with box.engine.begin() as connection:
        connection.exec_driver_sql("DROP TRIGGER audit_events_no_early_delete")
        connection.exec_driver_sql(
            "DELETE FROM audit_events WHERE action = 'document.uploaded'"
        )

    with box.sessions() as session:
        result = reconcile(session)
        problems = verify_trail(session)

    assert result["uploads_without_event"] == [document_id]
    assert any("audit_events_no_early_delete" in p for p in problems)


def test_audit_trail_is_append_only_through_the_orm(box):
    from sqlalchemy.exc import DatabaseError

    upload_and_classify(box)

    with box.sessions() as session:
        event = session.scalar(select(AuditEvent))
        event.action = "document.deleted"
        with pytest.raises(DatabaseError, match="solo escritura"):
            session.commit()
