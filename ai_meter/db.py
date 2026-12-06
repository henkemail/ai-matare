"""Local SQLite. The file lives outside the repo.

Column names stay as they were so an existing database needs no migration.
"""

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
    """Prefer AI_METER_HOME, then AI_MATARE_HOME, then an existing ai-matare folder.

    A new default folder is used only when neither override is set and the old
    directory does not exist. Nothing is copied or renamed.
    """
    for key in ("AI_METER_HOME", "AI_MATARE_HOME"):
        override = os.environ.get(key, "").strip()
        if override:
            return Path(override)
    legacy = Path.home() / "Library" / "Application Support" / "ai-matare"
    if legacy.exists():
        return legacy
    return Path.home() / "Library" / "Application Support" / "ai-meter"


def _legacy_names() -> bool:
    """Old file names when the old env var or the old folder is in use.

    AI_METER_HOME selects the new names even if the path ends with ai-matare.
    AI_MATARE_HOME keeps matare.sqlite and rapport.html, which is what existing
    installs and older instructions expect.
    """
    if os.environ.get("AI_METER_HOME", "").strip():
        return False
    if os.environ.get("AI_MATARE_HOME", "").strip():
        return True
    return default_data_dir().name == "ai-matare"


def default_db_path() -> Path:
    name = "matare.sqlite" if _legacy_names() else "meter.sqlite"
    return default_data_dir() / name


def default_html_path() -> Path:
    name = "rapport.html" if _legacy_names() else "report.html"
    return default_data_dir() / name


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Wait at most 15 s for another writer instead of hanging.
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
