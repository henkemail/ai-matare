"""En mätomgång: läs lokal inloggning, hämta kvot, skriv en rad per källa."""

from __future__ import annotations

import math
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ai_matare.bot_auth import BotAuthError, load_valid_access_token
from ai_matare.bot_usage import BotUsageError, fetch_bot_usage
from ai_matare.codex_usage import CodexWindow, latest_snapshot
from ai_matare.db import connect, insert_row, load_rows
from ai_matare.grok_auth import GrokAuthError, load_valid_credential, refresh_credential
from ai_matare.grok_usage import GrokUsageError, fetch_plan_tier, fetch_usage
from ai_matare.labels import source_label
from ai_matare.redact import redact
from ai_matare.report import alder_sekunder, format_alder, write_html


def _lock(conn) -> None:
    conn.execute("BEGIN IMMEDIATE")


class _Buffert:
    """Samlar rader i minnet medan nätanropen pågår.

    Förut låstes databasen före nätanropen. Hängde ett anrop (nätverk eller
    nyckelringen) stod låset kvar och nästa körning fick "database is locked".
    Nu hålls skrivlåset bara när raderna skrivs.
    """

    def __init__(self) -> None:
        self.anrop: list[tuple[str, tuple]] = []

    def execute(self, sql: str, params: tuple = ()) -> None:
        self.anrop.append((sql, tuple(params)))

    def skriv_till(self, conn) -> None:
        for sql, params in self.anrop:
            conn.execute(sql, params)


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


def _aware(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _redan_sparad(conn, kalla: str, tid: datetime, procent: float) -> bool:
    record = conn.execute(
        """
        SELECT tid, procent_anvant FROM matningar
        WHERE kalla = ? AND ok = 1
        ORDER BY tid DESC, id DESC
        LIMIT 1
        """,
        (kalla,),
    ).fetchone()
    if record is None or record["procent_anvant"] is None or not record["tid"]:
        return False
    stored = _aware(datetime.fromisoformat(record["tid"])).replace(microsecond=0)
    observed = _aware(tid).replace(microsecond=0)
    if observed < stored:
        return True
    return observed == stored and abs(float(record["procent_anvant"]) - float(procent)) < 1e-6


def _spara_codex(conn, kalla: str, observed: datetime, window: CodexWindow, periodtyp: str) -> None:
    if _redan_sparad(conn, kalla, observed, window.used_percent):
        return
    insert_row(
        conn,
        tid=observed,
        kalla=kalla,
        procent_anvant=window.used_percent,
        aterstallning_tid=window.resets_at,
        plan=None,
        periodtyp=periodtyp,
        ok=True,
        fel=None,
    )


def collect_codex(conn, now: datetime, *, sessions_dir: Path | None = None) -> list[str]:
    """Läser senaste token_count ur sessionsloggarna. Inget nät och ingen auth-fil."""
    try:
        snap = latest_snapshot(sessions_dir)
    except Exception:
        return ["Codex: ingen data än"]
    if snap is None or (snap.primary is None and snap.secondary is None):
        return ["Codex: ingen data än"]
    age = format_alder(alder_sekunder(snap.observed_at, now))
    notes: list[str] = []
    if snap.primary is not None:
        _spara_codex(conn, "codex:5h", snap.observed_at, snap.primary, "5h")
        notes.append(f"Codex 5 h: {snap.primary.used_percent:.1f} % använt, dataålder {age}")
    if snap.secondary is not None:
        _spara_codex(conn, "codex:vecka", snap.observed_at, snap.secondary, "USAGE_PERIOD_TYPE_WEEKLY")
        notes.append(f"Codex vecka: {snap.secondary.used_percent:.1f} % använt, dataålder {age}")
    return notes or ["Codex: ingen data än"]


def _parse_procent(raw: str) -> float:
    text = raw.strip().replace("%", "").replace(" ", "").replace(",", ".")
    try:
        value = float(text)
    except ValueError as exc:
        raise ValueError("Procent ska vara ett tal mellan 0 och 100.") from exc
    if not math.isfinite(value) or value < 0 or value > 100:
        raise ValueError("Procent ska vara ett tal mellan 0 och 100.")
    return value


def _parse_fonster(raw: str | None) -> str:
    if raw is None or not raw.strip():
        return "5h"
    key = raw.strip().lower().replace(" ", "")
    if key == "5h":
        return "5h"
    if key == "vecka":
        return "vecka"
    raise ValueError("Fönster ska vara 5h eller vecka.")


def codex_manuell(
    *,
    procent: str,
    fonster: str | None,
    db_path: Path,
    html_path: Path,
    now: datetime | None = None,
) -> str:
    """Sparar en Codex-procent för hand. Läser inte loggar och anropar inte nätet."""
    value = _parse_procent(procent)
    kind = _parse_fonster(fonster)
    clock = now or datetime.now(timezone.utc)
    if kind == "vecka":
        kalla = "codex:vecka"
        periodtyp = "USAGE_PERIOD_TYPE_WEEKLY"
    else:
        kalla = "codex:5h"
        periodtyp = "5h"
    conn = connect(db_path)
    try:
        _lock(conn)
        insert_row(
            conn,
            tid=clock,
            kalla=kalla,
            procent_anvant=value,
            aterstallning_tid=None,
            plan="manuell",
            periodtyp=periodtyp,
            ok=True,
            fel=None,
        )
        conn.commit()
        rows = load_rows(conn)
    finally:
        conn.close()
    write_html(html_path, rows, demo=False, now=clock)
    os.chmod(db_path, 0o600)
    return f"{source_label(kalla)}: {value:.1f} % använt (manuellt)"


def samla(
    *,
    db_path: Path,
    html_path: Path,
    auth_path: Path | None = None,
    now: datetime | None = None,
    sessions_dir: Path | None = None,
) -> list[str]:
    clock = now or datetime.now(timezone.utc)
    # Nätanrop och nyckelring först, utan lås på databasen.
    buffert = _Buffert()
    notes = collect_grok(buffert, clock, auth_path=auth_path)
    notes.extend(collect_bot(buffert, clock))
    conn = connect(db_path)
    try:
        _lock(conn)
        buffert.skriv_till(conn)
        notes.extend(collect_codex(conn, clock, sessions_dir=sessions_dir))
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
            ("codex:5h", 12.0, 0.15),
            ("codex:vecka", 22.0, 0.35),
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
            if source == "codex:5h":
                return 12 + (48 - hours_ago) * 0.15
            if source == "codex:vecka":
                return 22 + (48 - hours_ago) * 0.35
            return 55 + (48 - hours_ago) * 0.2

        for moment in moments:
            hours_ago = max(0.0, (clock - moment).total_seconds() / 3600)
            for source, _base, _slope in series:
                if source.startswith("supergrok"):
                    plan = "GrokPro"
                elif source.startswith("codex:"):
                    plan = None
                else:
                    plan = "SuperGrok"
                periodtyp = "5h" if source == "codex:5h" else "USAGE_PERIOD_TYPE_WEEKLY"
                insert_row(
                    conn,
                    tid=moment,
                    kalla=source,
                    procent_anvant=round(used_percent(source, hours_ago), 2),
                    aterstallning_tid=reset,
                    plan=plan,
                    periodtyp=periodtyp,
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
