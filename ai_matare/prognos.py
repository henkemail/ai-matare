"""Veckoprognos. Inga nätverk.

Perioden börjar vid reset_tid minus sju dygn, med 0 % använt. Huvudprognosen
är snittakten: senaste procent delat med tiden sedan periodstart, dragen till
resetdatumet.

Codex kommer bara från sessionsloggar. Saknas en nyare Codex-mätning antas
användningen oförändrad, och förfluten tid räknas från periodstart till nu.
Samma regel gäller Codex 5 h, med det fönstrets längd.

Har fönstret redan återställts sedan senaste mätningen finns ingen mätning i
det aktuella fönstret. Då görs ingen prognos (utgangen=True) i stället för att
gamla siffror dras vidare.

Minsta kvadrat genom hela fönstret används inte som huvudprognos. Täta
mätningar på en platå väger då tyngre än förbrukningen och lutningen blir för
flack. Den räkningen görs bara på de senaste 48 timmarna och nämns när den
avviker mer än 20 % från huvudprognosen.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from ai_matare.aggregate import RESET_DROP
from ai_matare.db import Row
from ai_matare.labels import source_sort_key

VECKA = timedelta(days=7)
FEM_TIMMAR = timedelta(hours=5)
TIMMAR_48 = timedelta(hours=48)
MIN_PUNKTER = 2
_TAK = 100.0
_SKILJER = 0.20


@dataclass(frozen=True)
class Prognos:
    kalla: str
    punkter: tuple[tuple[datetime, float], ...]
    reset_tid: datetime | None
    takt_per_timme: float | None
    prognos_procent: float | None
    linje_vid_start: float | None
    nar_taket: datetime | None
    over_taket: bool
    prognos_48h: float | None = None
    period_start: datetime | None = None
    utgangen: bool = False


def skiljer_sig(a: float, b: float) -> bool:
    """Sant när två prognoser avviker mer än 20 % från den större."""
    bas = max(abs(a), abs(b))
    if bas <= 1e-9:
        return False
    return abs(a - b) / bas > _SKILJER


def prognoser(rows: list[Row], now: datetime | None = None) -> list[Prognos]:
    """En prognos per kvot som har veckofönster. Övriga källor hoppas över."""
    return _samla(rows, now, kind="vecka")


def femtimmarsprognoser(rows: list[Row], now: datetime | None = None) -> list[Prognos]:
    """Codex 5 h med samma snittakt. Tom lista om fönstret saknas."""
    return _samla(rows, now, kind="5h")


def _samla(rows: list[Row], now: datetime | None, *, kind: str) -> list[Prognos]:
    grouped: dict[str, list[Row]] = {}
    latest: dict[str, Row] = {}
    for row in rows:
        if not row.ok or row.procent_anvant is None:
            continue
        grouped.setdefault(row.kalla, []).append(row)
        latest[row.kalla] = row

    found: list[Prognos] = []
    for source in sorted(latest, key=source_sort_key):
        current = latest[source]
        if kind == "vecka":
            if not _ar_vecka(current):
                continue
            period = VECKA
        elif current.kalla != "codex:5h":
            continue
        else:
            period = FEM_TIMMAR
        points = [row for row in grouped[source] if row.periodtyp == current.periodtyp]
        points.sort(key=lambda item: (_aware(item.tid), item.procent_anvant or 0))
        found.append(_en_prognos(source, points, now=now, period=period))
    return found


def _en_prognos(
    source: str,
    points: list[Row],
    *,
    now: datetime | None = None,
    period: timedelta = VECKA,
) -> Prognos:
    if not points:
        return _tom(source, (), None)
    current = points[_index_efter_droppe(points) :]
    reset = _senaste_reset(current)
    if reset is None:
        samples = tuple((_aware(row.tid), float(row.procent_anvant or 0)) for row in current)
        return _tom(source, samples, None)
    if now is not None and _aware(now) >= reset:
        samples = tuple((_aware(row.tid), float(row.procent_anvant or 0)) for row in current)
        return Prognos(source, samples, reset, None, None, None, None, False, utgangen=True)
    period_start = reset - period
    current = [row for row in current if period_start <= _aware(row.tid) <= reset]
    samples = tuple((_aware(row.tid), float(row.procent_anvant or 0)) for row in current)
    if not samples:
        return _tom(source, samples, reset)
    latest_t, latest_p = samples[-1]
    anchor = _ankare(source, latest_t, now)
    elapsed = (anchor - period_start).total_seconds()
    if elapsed <= 0:
        return _tom(source, samples, reset)
    rate = latest_p / elapsed
    prognos = rate * period.total_seconds()
    over = prognos > _TAK + 1e-4
    nar = period_start + timedelta(seconds=_TAK / rate) if over and rate > 1e-12 else None
    return Prognos(
        kalla=source,
        punkter=samples,
        reset_tid=reset,
        takt_per_timme=rate * 3600.0,
        prognos_procent=prognos,
        linje_vid_start=0.0,
        nar_taket=nar,
        over_taket=over,
        prognos_48h=_prognos_48h(samples, reset),
        period_start=period_start,
    )


def _ankare(source: str, latest_t: datetime, now: datetime | None) -> datetime:
    """Codex utan nyare mätning står stilla. Tiden går ändå vidare till nu."""
    if now is None or not source.startswith("codex:"):
        return latest_t
    clock = _aware(now)
    if clock > latest_t:
        return clock
    return latest_t


def _tom(source: str, samples: tuple[tuple[datetime, float], ...], reset: datetime | None) -> Prognos:
    return Prognos(source, samples, reset, None, None, None, None, False)


def _ar_vecka(row: Row) -> bool:
    if row.kalla == "codex:5h":
        return False
    period = (row.periodtyp or "").lower()
    if "week" in period or "vecka" in period:
        return True
    return row.kalla == "codex:vecka"


def _index_efter_droppe(points: list[Row]) -> int:
    start = 0
    prev: float | None = None
    for index, row in enumerate(points):
        percent = float(row.procent_anvant or 0)
        if prev is not None and percent < prev - RESET_DROP:
            start = index
        prev = percent
    return start


def _senaste_reset(points: list[Row]) -> datetime | None:
    found: datetime | None = None
    for row in points:
        tid = _reset_tid(row)
        if tid is not None:
            found = tid
    return found


def _reset_tid(row: Row) -> datetime | None:
    if row.aterstallning_tid is not None:
        return _aware(row.aterstallning_tid)
    if row.sekunder_till_aterstallning is None:
        return None
    return _aware(row.tid) + timedelta(seconds=int(row.sekunder_till_aterstallning))


def _prognos_48h(
    samples: tuple[tuple[datetime, float], ...],
    reset: datetime,
) -> float | None:
    latest_t = samples[-1][0]
    grans = latest_t - TIMMAR_48
    recent = tuple(sample for sample in samples if sample[0] >= grans)
    if len(recent) < MIN_PUNKTER:
        return None
    fit = _minsta_kvadrat(recent)
    if fit is None:
        return None
    slope, intercept = fit
    return slope * reset.timestamp() + intercept


def _minsta_kvadrat(samples: tuple[tuple[datetime, float], ...]) -> tuple[float, float] | None:
    xs = [tid.timestamp() for tid, _ in samples]
    ys = [percent for _, percent in samples]
    count = float(len(xs))
    mean_x = sum(xs) / count
    mean_y = sum(ys) / count
    var = sum((item - mean_x) ** 2 for item in xs)
    if var <= 0:
        return None
    cov = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    slope = cov / var
    return slope, mean_y - slope * mean_x


def _aware(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)
