"""
Consulta y mantenimiento del registro de auditoría (GOV-02).

Uso:
    python -m scripts.audit_report list [--action A] [--entity-id ID]
                                        [--since AAAA-MM-DD] [--limit N]
                                        [--json]
    python -m scripts.audit_report verify
    python -m scripts.audit_report reconcile [--since AAAA-MM-DD]
    python -m scripts.audit_report purge --archive-dir CARPETA

``verify`` y ``reconcile`` terminan con código 1 si encuentran problemas.

El registro es información Restringida (docs/data_governance.md): por eso
se consulta desde esta herramienta, con acceso a la base de datos, y no
mediante un endpoint HTTP.
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from app.audit import (
    AUDIT_RETENTION_DAYS,
    event_to_dict,
    list_events,
    purge_expired_events,
    reconcile,
    verify_trail,
)


def parse_date(text):
    return datetime.strptime(text, "%Y-%m-%d").replace(tzinfo=timezone.utc)


def build_parser():
    parser = argparse.ArgumentParser(
        description="Registro de auditoría de Norte Lúdico AI"
    )
    commands = parser.add_subparsers(dest="command", required=True)

    listing = commands.add_parser("list", help="Muestra eventos recientes.")
    listing.add_argument("--action")
    listing.add_argument("--entity-id")
    listing.add_argument("--since", type=parse_date)
    listing.add_argument("--limit", type=int, default=50)
    listing.add_argument(
        "--json", action="store_true", help="Una línea JSON por evento."
    )

    commands.add_parser(
        "verify", help="Comprueba triggers y validez de los eventos."
    )

    recon = commands.add_parser(
        "reconcile",
        help="Busca registros sin su evento de auditoría.",
    )
    recon.add_argument(
        "--since", type=parse_date,
        help="Ignora los registros anteriores a esta fecha.",
    )

    purge = commands.add_parser(
        "purge",
        help=f"Exporta y borra eventos de más de {AUDIT_RETENTION_DAYS} días.",
    )
    purge.add_argument("--archive-dir", type=Path, required=True)

    return parser


def run_list(session, args, out):
    events = list_events(
        session,
        action=args.action,
        entity_id=args.entity_id,
        since=args.since,
        limit=args.limit,
    )

    for event in events:
        data = event_to_dict(event)
        if args.json:
            print(json.dumps(data, ensure_ascii=False, sort_keys=True), file=out)
        else:
            details = (
                json.dumps(data["details"], ensure_ascii=False, sort_keys=True)
                if data["details"] else "-"
            )
            print(
                f"{data['created_at']} | {data['action']} | "
                f"{data['entity_type']}:{data['entity_id']} | "
                f"{data['actor_id'] or 'sin identificar'} | {details}",
                file=out,
            )

    print(f"{len(events)} evento(s).", file=out)
    return 0


def run_verify(session, args, out):
    problems = verify_trail(session)

    if not problems:
        print("Registro íntegro: triggers instalados y eventos válidos.", file=out)
        return 0

    for problem in problems:
        print(f"- {problem}", file=out)
    print(f"{len(problems)} problema(s).", file=out)
    return 1


def run_reconcile(session, args, out):
    result = reconcile(session, since=args.since)
    total = sum(len(ids) for ids in result.values())

    for kind, ids in result.items():
        print(f"{kind}: {len(ids)}", file=out)
        for identifier in ids:
            print(f"  - {identifier}", file=out)

    if total == 0:
        print("Conciliado: cada registro tiene su evento.", file=out)
        return 0

    print(
        "Hay registros sin evento. Los creados antes de activar la "
        "auditoría son esperables; use --since para ignorarlos.",
        file=out,
    )
    return 1


def run_purge(session, args, out):
    outcome = purge_expired_events(session, args.archive_dir)

    if outcome["purged"] == 0:
        print("No hay eventos fuera del periodo de retención.", file=out)
    else:
        print(
            f"{outcome['purged']} evento(s) exportados a "
            f"{outcome['archive']} (sha256 {outcome['sha256']}) y borrados.",
            file=out,
        )

    return 0


COMMANDS = {
    "list": run_list,
    "verify": run_verify,
    "reconcile": run_reconcile,
    "purge": run_purge,
}


def main(argv=None, session_factory=None, out=None):
    args = build_parser().parse_args(argv)
    out = out or sys.stdout

    if session_factory is None:
        from app.database.connection import SessionLocal as session_factory

    with session_factory() as session:
        return COMMANDS[args.command](session, args, out)


if __name__ == "__main__":
    sys.exit(main())
