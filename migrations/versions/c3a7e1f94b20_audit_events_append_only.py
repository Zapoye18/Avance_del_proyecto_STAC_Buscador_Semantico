"""make audit_events append-only

Revision ID: c3a7e1f94b20
Revises: 9f32cf587d46
Create Date: 2026-11-29 21:30:00.000000
"""

from typing import Sequence, Union

from alembic import op


revision: str = 'c3a7e1f94b20'
down_revision: Union[str, Sequence[str], None] = '9f32cf587d46'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# El SQL se escribe completo (no se importa de app.audit) para que la
# migración siga siendo la misma aunque el código cambie. El periodo de
# retención (365 días) forma parte de este SQL: si cambia, hace falta una
# migración nueva.

def upgrade() -> None:
    op.execute(
        "CREATE TRIGGER IF NOT EXISTS audit_events_no_update "
        "BEFORE UPDATE ON audit_events "
        "BEGIN "
        "SELECT RAISE(ABORT, "
        "'audit_events es de solo escritura: no se permiten "
        "modificaciones'); "
        "END"
    )
    op.execute(
        "CREATE TRIGGER IF NOT EXISTS audit_events_no_early_delete "
        "BEFORE DELETE ON audit_events "
        "WHEN OLD.created_at > datetime('now', '-365 days') "
        "BEGIN "
        "SELECT RAISE(ABORT, "
        "'audit_events: no se pueden borrar eventos dentro del "
        "periodo de retencion'); "
        "END"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS audit_events_no_early_delete")
    op.execute("DROP TRIGGER IF EXISTS audit_events_no_update")
