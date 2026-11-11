"""En mätomgång: läs lokal inloggning, hämta kvot, skriv en rad per källa."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ai_matare.bot_auth import BotAuthError, load_valid_access_token
from ai_matare.bot_usage import BotUsageError, fetch_bot_usage
from ai_matare.db import connect, insert_row, load_rows
from ai_matare.grok_auth import GrokAuthError, load_valid_credential, refresh_credential
from ai_matare.grok_usage import GrokUsageError, fetch_plan_tier, fetch_usage
from ai_matare.redact import redact
from ai_matare.report import write_html


def _lock(conn) -> None:
    conn.execute("BEGIN IMMEDIATE")


def collect_grok(conn, now: datetime, *, auth_path: Path | None = None) -> list[str]:
    notes: list[str] = []
    try:
        cred = load_valid_credential(auth_path)
    except GrokAuthError as exc:
        insert_row(
            conn,
            tid=now,
            kalla="supergrok",
            procent_anvant=None,
            aterstallning_tid=None,
            plan=None,
            periodtyp=None,
            ok=False,
            fel=redact(str(exc)),
        )
        return [f"SuperGrok: {exc}"]

    try:
        try:
            snap = fetch_usage(cred.access_token)
        except GrokUsageError as exc:
            if not exc.unauthorized:
                raise
            cred = refresh_credential(cred, auth_path)
            snap = fetch_usage(cred.access_token)
    except (GrokUsageError, GrokAuthError) as exc:
        insert_row(
            conn,
            tid=now,
            kalla="supergrok",
            procent_anvant=None,
            aterstallning_tid=None,
            plan=None,
            periodtyp=None,
            ok=False,
            fel=redact(str(exc)),
        )
        return [f"SuperGrok: {exc}"]

    plan = fetch_plan_tier(cred.access_token)
    insert_row(
        conn,
        tid=now,
        kalla="supergrok",
        procent_anvant=snap.used_percent,
        aterstallning_tid=snap.period_end,
        plan=plan,
        periodtyp=snap.period_type,
        ok=True,
        fel=None,
    )
    notes.append(f"SuperGrok: {snap.used_percent:.1f} % använt")
    for product in snap.products:
        insert_row(
            conn,
            tid=now,
            kalla=f"supergrok:{product.product}",
            procent_anvant=product.usage_percent,
            aterstallning_tid=snap.period_end,
            plan=plan,
            periodtyp=snap.period_type,
            ok=True,
            fel=None,
        )
        notes.append(f"  {product.product}: {product.usage_percent:.1f} %")
    return notes


def collect_bot(conn, now: datetime) -> list[str]:
    try:
        token = load_valid_access_token()
        snap = fetch_bot_usage(token)
    except (BotAuthError, BotUsageError) as exc:
        insert_row(
            conn,
            tid=now,
            kalla="grok-bot",
            procent_anvant=None,
            aterstallning_tid=None,
            plan=None,
            periodtyp=None,
            ok=False,
            fel=redact(str(exc)),
        )
        return [f"Grok Bot: {exc}"]
    insert_row(
        conn,
        tid=now,
        kalla="grok-bot",
        procent_anvant=snap.used_percent,
        aterstallning_tid=snap.period_end,
        plan=snap.plan_label,
        periodtyp="USAGE_PERIOD_TYPE_WEEKLY",
        ok=True,
        fel=None,
    )
    return [f"Grok Bot: {snap.used_percent:.1f} % använt"]


def samla(*, db_path: Path, html_path: Path, auth_path: Path | None = None, now: datetime | None = None) -> list[str]:
    clock = now or datetime.now(timezone.utc)
    conn = connect(db_path)
    try:
        _lock(conn)
        notes = collect_grok(conn, clock, auth_path=auth_path)
        notes.extend(collect_bot(conn, clock))
        conn.commit()
        rows = load_rows(conn)
    finally:
        conn.close()
    write_html(html_path, rows, demo=False, now=clock)
    os.chmod(db_path, 0o600)
    return notes


def demo(*, db_path: Path, html_path: Path, now: datetime | None = None) -> int:
    """Två exempelpunkter med 15 minuters mellanrum, plus ett dygn bakåt så graferna syns."""
    clock = now or datetime.now(timezone.utc)
    if db_path.exists():
        db_path.unlink()
    conn = connect(db_path)
    count = 0
    try:
        series = [
            ("supergrok", 41.0, 0.35),
            ("supergrok:GrokBuild", 28.0, 0.22),
            ("supergrok:GrokChat", 11.0, 0.08),
            ("grok-bot", 63.0, 0.15),
        ]
        reset = clock + timedelta(days=3, hours=4)
        # 48 timmar bakåt, varannan timme, plus två punkter med 15 minuters mellanrum.
        moments = [clock - timedelta(hours=hours) for hours in range(48, 0, -2)]
        moments.append(clock - timedelta(minutes=15))
        moments.append(clock)

        def used_percent(source: str, hours_ago: float) -> float:
            # SuperGrok klättrar, faller (återställning) och klättrar igen.
            if source == "supergrok":
                if hours_ago > 20:
                    return 62 + (48 - hours_ago) * 0.5
                return 14 + (20 - hours_ago) * 1.1
            if source == "supergrok:GrokBuild":
                if hours_ago > 20:
                    return 40 + (48 - hours_ago) * 0.3
                return 9 + (20 - hours_ago) * 0.7
            if source == "supergrok:GrokChat":
                return max(0.0, 18 - hours_ago * 0.25)
            return 55 + (48 - hours_ago) * 0.2

        for moment in moments:
            hours_ago = max(0.0, (clock - moment).total_seconds() / 3600)
            for source, _base, _slope in series:
                insert_row(
                    conn,
                    tid=moment,
                    kalla=source,
                    procent_anvant=round(used_percent(source, hours_ago), 2),
                    aterstallning_tid=reset,
                    plan="GrokPro" if source.startswith("supergrok") else "SuperGrok",
                    periodtyp="USAGE_PERIOD_TYPE_WEEKLY",
                    ok=True,
                    fel=None,
                )
                count += 1
        conn.commit()
        rows = load_rows(conn)
    finally:
        conn.close()
    write_html(html_path, rows, demo=True, now=clock)
    return count
