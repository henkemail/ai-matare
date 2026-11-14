"""Lokal SQLite. Filen ska ligga utanför repot."""

from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS matningar (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  tid TEXT NOT NULL,
  kalla TEXT NOT NULL,
  procent_anvant REAL,
  aterstallning_tid TEXT,
  sekunder_till_aterstallning INTEGER,
  plan TEXT,
  periodtyp TEXT,
  ok INTEGER NOT NULL DEFAULT 1,
  fel TEXT
);
CREATE INDEX IF NOT EXISTS idx_matningar_kalla_tid ON matningar (kalla, tid);
"""


@dataclass
class Row:
    tid: datetime
    kalla: str
    procent_anvant: float | None
    aterstallning_tid: datetime | None
    sekunder_till_aterstallning: int | None
    plan: str | None
    periodtyp: str | None
    ok: bool
    fel: str | None


def default_data_dir() -> Path:
    override = os.environ.get("AI_MATARE_HOME", "").strip()
    if override:
        return Path(override)
    return Path.home() / "Library" / "Application Support" / "ai-matare"


def default_db_path() -> Path:
    return default_data_dir() / "matare.sqlite"


def default_html_path() -> Path:
    return default_data_dir() / "rapport.html"


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Vänta högst 15 s på en annan körning som skriver, i stället för att hänga.
    conn = sqlite3.connect(path, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    os.chmod(path, 0o600)
    return conn


def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def _parse(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value)


def insert_row(
    conn: sqlite3.Connection,
    *,
    tid: datetime,
    kalla: str,
    procent_anvant: float | None,
    aterstallning_tid: datetime | None,
    plan: str | None,
    periodtyp: str | None,
    ok: bool,
    fel: str | None,
) -> None:
    seconds = None
    if aterstallning_tid is not None:
        if aterstallning_tid.tzinfo is None:
            aterstallning_tid = aterstallning_tid.replace(tzinfo=timezone.utc)
        now = tid if tid.tzinfo else tid.replace(tzinfo=timezone.utc)
        seconds = int((aterstallning_tid - now).total_seconds())
    conn.execute(
        """
        INSERT INTO matningar (
          tid, kalla, procent_anvant, aterstallning_tid,
          sekunder_till_aterstallning, plan, periodtyp, ok, fel
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            _iso(tid),
            kalla,
            procent_anvant,
            _iso(aterstallning_tid),
            seconds,
            plan,
            periodtyp,
            1 if ok else 0,
            fel,
        ),
    )


def load_rows(conn: sqlite3.Connection) -> list[Row]:
    found = []
    for record in conn.execute("SELECT * FROM matningar ORDER BY tid ASC, id ASC"):
        found.append(
            Row(
                tid=_parse(record["tid"]) or datetime.now(timezone.utc),
                kalla=record["kalla"],
                procent_anvant=record["procent_anvant"],
                aterstallning_tid=_parse(record["aterstallning_tid"]),
                sekunder_till_aterstallning=record["sekunder_till_aterstallning"],
                plan=record["plan"],
                periodtyp=record["periodtyp"],
                ok=bool(record["ok"]),
                fel=record["fel"],
            )
        )
    return found
