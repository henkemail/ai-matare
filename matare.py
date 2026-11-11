#!/usr/bin/env python3
"""AI-kvotmätare. Kör `python3 matare.py samla` en gång, eller via launchd var 15:e minut."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ai_matare.collect import demo, samla  # noqa: E402
from ai_matare.db import connect, default_db_path, default_html_path, load_rows  # noqa: E402
from ai_matare.labels import source_label  # noqa: E402
from ai_matare.report import write_html  # noqa: E402


def _cmd_samla(_: argparse.Namespace) -> int:
    notes = samla(db_path=default_db_path(), html_path=default_html_path())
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
        return 0
    conn = connect(path)
    try:
        rows = load_rows(conn)
    finally:
        conn.close()
    if not rows:
        print("Inga mätningar.")
        return 0
    last_tid = max(row.tid for row in rows)
    print(f"Senaste omgången {last_tid.astimezone().strftime('%Y-%m-%d %H:%M')}")
    for row in rows:
        if row.tid != last_tid:
            continue
        if row.ok and row.procent_anvant is not None:
            kvar = max(0.0, 100.0 - row.procent_anvant)
            print(f"{source_label(row.kalla)}: {kvar:.1f} % kvar ({row.procent_anvant:.1f} % använt)")
        else:
            print(f"{source_label(row.kalla)}: {row.fel or 'misslyckades'}")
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
