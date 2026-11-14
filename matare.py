#!/usr/bin/env python3
"""AI-kvotmätare. Kör `python3 matare.py samla` en gång, eller via launchd var 15:e minut."""

from __future__ import annotations

import argparse
import signal
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ai_matare.collect import codex_manuell, demo, samla  # noqa: E402
from ai_matare.db import Row, connect, default_db_path, default_html_path, load_rows  # noqa: E402
from ai_matare.labels import source_label, source_sort_key  # noqa: E402
from ai_matare.report import alder_sekunder, format_alder, write_html  # noqa: E402


# Övre gräns för en hel mätomgång. Varje anrop har egen tidsgräns, men t.ex.
# DNS-uppslag saknar det. Då avbryts omgången hellre än att den hänger.
SAMLA_MAX_SEKUNDER = 120


class _Tidsgrans(Exception):
    pass


def _avbryt(_signum, _frame) -> None:  # noqa: ANN001
    raise _Tidsgrans()


def _cmd_samla(_: argparse.Namespace) -> int:
    previous = signal.signal(signal.SIGALRM, _avbryt)
    signal.alarm(SAMLA_MAX_SEKUNDER)
    try:
        notes = samla(db_path=default_db_path(), html_path=default_html_path())
    except _Tidsgrans:
        print(f"Mätomgången avbröts efter {SAMLA_MAX_SEKUNDER} s (tidsgräns). Inget sparades.", file=sys.stderr)
        return 3
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)
    for line in notes:
        print(line)
    print(f"Databas: {default_db_path()}")
    print(f"Rapport: {default_html_path()}")
    return 0


def _cmd_rapport(_: argparse.Namespace) -> int:
    conn = connect(default_db_path())
    try:
        rows = load_rows(conn)
    finally:
        conn.close()
    write_html(default_html_path(), rows, demo=False)
    print(f"Rapport: {default_html_path()}")
    return 0


def _cmd_senaste(_: argparse.Namespace) -> int:
    path = default_db_path()
    if not path.exists():
        print("Ingen databas ännu.")
        print("Codex: ingen data än")
        return 0
    conn = connect(path)
    try:
        rows = load_rows(conn)
    finally:
        conn.close()
    if not rows:
        print("Inga mätningar.")
        print("Codex: ingen data än")
        return 0
    latest: dict[str, Row] = {}
    for row in rows:
        latest[row.kalla] = row
    last_tid = max(row.tid for row in rows)
    print(f"Senaste omgången {last_tid.astimezone().strftime('%Y-%m-%d %H:%M')}")
    now = datetime.now(timezone.utc)
    for source in sorted(latest, key=source_sort_key):
        row = latest[source]
        if row.ok and row.procent_anvant is not None:
            kvar = max(0.0, 100.0 - row.procent_anvant)
            line = f"{source_label(row.kalla)}: {kvar:.1f} % kvar ({row.procent_anvant:.1f} % använt)"
            if row.kalla.startswith("codex:"):
                line += f", dataålder {format_alder(alder_sekunder(row.tid, now))}"
            print(line)
        else:
            print(f"{source_label(row.kalla)}: {row.fel or 'misslyckades'}")
    if not any(source.startswith("codex:") and latest[source].ok and latest[source].procent_anvant is not None for source in latest):
        print("Codex: ingen data än")
    return 0


def _cmd_codex_manuell(args: argparse.Namespace) -> int:
    try:
        note = codex_manuell(
            procent=args.procent,
            fonster=args.fonster,
            db_path=default_db_path(),
            html_path=default_html_path(),
        )
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(note)
    print(f"Databas: {default_db_path()}")
    print(f"Rapport: {default_html_path()}")
    return 0


def _cmd_demo(args: argparse.Namespace) -> int:
    db_path = Path(args.databas)
    html_path = Path(args.html)
    if "Application Support" in str(db_path):
        print("Demo skriver inte till den riktiga databasen.", file=sys.stderr)
        return 2
    count = demo(db_path=db_path, html_path=html_path)
    print(f"Skrev {count} exempelrader.")
    print(f"Databas: {db_path}")
    print(f"Rapport: {html_path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lokal AI-kvotmätare")
    sub = parser.add_subparsers(dest="kommando", required=True)

    sub.add_parser("samla", help="Hämta kvoter och lägg till en rad").set_defaults(func=_cmd_samla)
    sub.add_parser("rapport", help="Bygg om HTML från databasen").set_defaults(func=_cmd_rapport)
    sub.add_parser("senaste", help="Visa senaste mätningen").set_defaults(func=_cmd_senaste)
    manuell = sub.add_parser("codex-manuell", help="Spara en Codex-procent för hand")
    manuell.add_argument("procent", help="Använd procent, 0 till 100")
    manuell.add_argument("fonster", nargs="?", default="5h", help="5h (standard) eller vecka")
    manuell.set_defaults(func=_cmd_codex_manuell)
    demo_parser = sub.add_parser("demo", help="Bygg exempelrapport, rör inte riktiga kvoter")
    demo_parser.add_argument("--databas", default=str(ROOT / ".demo" / "matare.sqlite"))
    demo_parser.add_argument("--html", default=str(ROOT / ".demo" / "rapport.html"))
    demo_parser.set_defaults(func=_cmd_demo)

    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
