"""Förbrukning mellan mätpunkter. En återställning (procenten faller) nollställer intervallet."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from ai_matare.db import Row

RESET_DROP = 1.0


@dataclass
class Step:
    tid: datetime
    kalla: str
    procent: float
    delta: float
    reset: bool


@dataclass
class Bucket:
    nyckel: str
    etikett: str
    kalla: str
    forbrukning: float
    start_procent: float
    slut_procent: float
    aterstallningar: int
    antal: int


def steps_for(rows: list[Row]) -> list[Step]:
    by_source: dict[str, list[Row]] = {}
    for row in rows:
        if not row.ok or row.procent_anvant is None:
            continue
        by_source.setdefault(row.kalla, []).append(row)
    out: list[Step] = []
    for source, group in by_source.items():
        group.sort(key=lambda item: item.tid)
        prev: float | None = None
        for row in group:
            percent = float(row.procent_anvant)
            if prev is None:
                delta = 0.0
                reset = False
            elif percent < prev - RESET_DROP:
                delta = percent
                reset = True
            else:
                delta = max(0.0, percent - prev)
                reset = False
            out.append(Step(tid=row.tid, kalla=source, procent=percent, delta=delta, reset=reset))
            prev = percent
    out.sort(key=lambda item: (item.tid, item.kalla))
    return out


def _local(dt: datetime) -> datetime:
    return dt.astimezone()


def buckets(rows: list[Row], kind: str) -> list[Bucket]:
    grouped: dict[tuple[str, str], list[Step]] = {}
    labels: dict[str, str] = {}
    for step in steps_for(rows):
        local = _local(step.tid)
        if kind == "dag":
            key = local.strftime("%Y-%m-%d")
            label = local.strftime("%Y-%m-%d")
        elif kind == "vecka":
            iso = local.isocalendar()
            key = f"{iso.year}-V{iso.week:02d}"
            label = f"{iso.year} vecka {iso.week}"
        elif kind == "manad":
            key = local.strftime("%Y-%m")
            label = local.strftime("%Y-%m")
        else:
            raise ValueError(kind)
        labels[key] = label
        grouped.setdefault((key, step.kalla), []).append(step)

    result: list[Bucket] = []
    for (key, source), group in grouped.items():
        group.sort(key=lambda item: item.tid)
        result.append(
            Bucket(
                nyckel=key,
                etikett=labels[key],
                kalla=source,
                forbrukning=sum(item.delta for item in group),
                start_procent=group[0].procent,
                slut_procent=group[-1].procent,
                aterstallningar=sum(1 for item in group if item.reset),
                antal=len(group),
            )
        )
    result.sort(key=lambda item: (item.nyckel, item.kalla), reverse=True)
    return result
