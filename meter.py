#!/usr/bin/env python3
"""Local AI quota meter. Run `python3 meter.py collect` once, or via launchd every 15 minutes."""

from __future__ import annotations

import argparse
import signal
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ai_meter.collect import codex_manuell, collect, demo  # noqa: E402
from ai_meter.db import Row, connect, default_db_path, default_html_path, load_rows  # noqa: E402
from ai_meter.labels import source_label, source_sort_key  # noqa: E402
from ai_meter.report import alder_sekunder, format_alder, write_html  # noqa: E402

# Upper bound for one collection pass. Each call has its own timeout, but
# DNS lookup does not. The pass is aborted rather than left hanging.
COLLECT_MAX_SECONDS = 120


class _TimeLimit(Exception):
    pass


def _abort(_signum, _frame) -> None:  # noqa: ANN001
    raise _TimeLimit()


def _cmd_collect(_: argparse.Namespace) -> int:
    previous = signal.signal(signal.SIGALRM, _abort)
    signal.alarm(COLLECT_MAX_SECONDS)
    try:
        notes = collect(db_path=default_db_path(), html_path=default_html_path())
    except _TimeLimit:
        print(
            f"Collection stopped after {COLLECT_MAX_SECONDS} s (time limit). Nothing was saved.",
            file=sys.stderr,
        )
        return 3
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)
    for line in notes:
        print(line)
    print(f"Database: {default_db_path()}")
    print(f"Report: {default_html_path()}")
    return 0


def _cmd_report(_: argparse.Namespace) -> int:
    conn = connect(default_db_path())
    try:
        rows = load_rows(conn)
    finally:
        conn.close()
    write_html(default_html_path(), rows, demo=False)
    print(f"Report: {default_html_path()}")
    return 0


def _cmd_latest(_: argparse.Namespace) -> int:
    path = default_db_path()
    if not path.exists():
        print("No database yet.")
        print("Codex: no data yet")
        return 0
    conn = connect(path)
    try:
        rows = load_rows(conn)
    finally:
        conn.close()
    if not rows:
        print("No measurements.")
        print("Codex: no data yet")
        return 0
    latest: dict[str, Row] = {}
    for row in rows:
        latest[row.kalla] = row
    last_tid = max(row.tid for row in rows)
    print(f"Latest pass {last_tid.astimezone().strftime('%Y-%m-%d %H:%M')}")
    now = datetime.now(timezone.utc)
    for source in sorted(latest, key=source_sort_key):
        row = latest[source]
        if row.ok and row.procent_anvant is not None:
            kvar = max(0.0, 100.0 - row.procent_anvant)
            line = f"{source_label(row.kalla)}: {kvar:.1f}% left ({row.procent_anvant:.1f}% used)"
            if row.kalla.startswith("codex:"):
                line += f", data age {format_alder(alder_sekunder(row.tid, now))}"
            print(line)
        else:
            print(f"{source_label(row.kalla)}: {row.fel or 'failed'}")
    if not any(
        source.startswith("codex:") and latest[source].ok and latest[source].procent_anvant is not None
        for source in latest
    ):
        print("Codex: no data yet")
    return 0


def _cmd_codex_manual(args: argparse.Namespace) -> int:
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
    print(f"Database: {default_db_path()}")
    print(f"Report: {default_html_path()}")
    return 0


def _cmd_demo(args: argparse.Namespace) -> int:
    db_path = Path(args.database)
    html_path = Path(args.html)
    if "Application Support" in str(db_path):
        print("Demo does not write to the real database.", file=sys.stderr)
        return 2
    count = demo(db_path=db_path, html_path=html_path)
    print(f"Wrote {count} sample rows.")
    print(f"Database: {db_path}")
    print(f"Report: {html_path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Local AI quota meter")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("collect", help="Fetch quotas and append a row").set_defaults(func=_cmd_collect)
    sub.add_parser("samla", help="Alias for collect").set_defaults(func=_cmd_collect)
    sub.add_parser("report", help="Rebuild the HTML from the database").set_defaults(func=_cmd_report)
    sub.add_parser("rapport", help="Alias for report").set_defaults(func=_cmd_report)
    sub.add_parser("latest", help="Show the latest measurement").set_defaults(func=_cmd_latest)
    sub.add_parser("senaste", help="Alias for latest").set_defaults(func=_cmd_latest)
    manual = sub.add_parser("codex-manual", help="Save a Codex percent by hand")
    manual.add_argument("procent", help="Used percent, 0 to 100 (a decimal comma is accepted)")
    manual.add_argument("fonster", nargs="?", default="5h", help="5h (default) or week (alias: vecka)")
    manual.set_defaults(func=_cmd_codex_manual)
    legacy = sub.add_parser("codex-manuell", help="Alias for codex-manual")
    legacy.add_argument("procent", help="Used percent, 0 to 100 (a decimal comma is accepted)")
    legacy.add_argument("fonster", nargs="?", default="5h", help="5h (default) or week (alias: vecka)")
    legacy.set_defaults(func=_cmd_codex_manual)
    demo_parser = sub.add_parser("demo", help="Build a sample report; does not touch real quotas")
    demo_parser.add_argument("--database", "--databas", default=str(ROOT / ".demo" / "meter.sqlite"))
    demo_parser.add_argument("--html", default=str(ROOT / ".demo" / "report.html"))
    demo_parser.set_defaults(func=_cmd_demo)

    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
