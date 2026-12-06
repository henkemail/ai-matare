"""Codex quota from local session logs. No network and no auth file.

The logs are read backwards, one line at a time. Only token_count lines with
rate_limits are used. Percent, window length, and reset time are kept.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

_PERCENT_KEYS = (
    "used_percent",
    "usedPercent",
    "usage_percent",
    "usagePercent",
    "percent_used",
    "percentUsed",
)
_WINDOW_KEYS = (
    "window_minutes",
    "windowMinutes",
    "window_mins",
    "windowMins",
    "window_duration_mins",
    "windowDurationMins",
)
_RESET_AT_KEYS = ("resets_at", "resetsAt", "reset_at", "resetAt")
_RESET_IN_KEYS = (
    "resets_in_seconds",
    "resetsInSeconds",
    "reset_in_seconds",
    "resetInSeconds",
    "resets_in",
    "resetsIn",
)
_RATE_KEYS = ("rate_limits", "rateLimits", "rate_limit", "rateLimit")
_TIME_KEYS = ("timestamp", "time", "ts", "created_at", "createdAt")


@dataclass(frozen=True)
class CodexWindow:
    used_percent: float
    window_minutes: int | None
    resets_at: datetime | None


@dataclass(frozen=True)
class CodexSnapshot:
    observed_at: datetime
    primary: CodexWindow | None
    secondary: CodexWindow | None


def default_sessions_dir() -> Path:
    return Path.home() / ".codex" / "sessions"


def parse_rate_limits_line(line: str, fallback_time: datetime | None = None) -> CodexSnapshot | None:
    try:
        data = json.loads(line)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    return parse_event(data, fallback_time)


def parse_event(data: dict, fallback_time: datetime | None = None) -> CodexSnapshot | None:
    if not _is_token_count(data):
        return None
    blob = _find_rate_limits(data)
    if blob is None:
        return None
    observed = _event_time(data) or _as_utc(fallback_time)
    if observed is None:
        return None
    primary, secondary = _windows_from(blob, observed)
    if primary is None and secondary is None:
        single = _parse_window(blob, observed)
        if single is not None:
            if _is_week(None, single.window_minutes):
                secondary = single
            else:
                primary = single
    if primary is None and secondary is None:
        return None
    return CodexSnapshot(observed_at=observed, primary=primary, secondary=secondary)


def latest_snapshot(sessions_dir: Path | None = None) -> CodexSnapshot | None:
    """Latest quota event. Newest file first. None if there are no logs."""
    root = sessions_dir if sessions_dir is not None else default_sessions_dir()
    try:
        if not root.is_dir():
            return None
        files = [path for path in root.rglob("*.jsonl") if path.is_file()]
    except OSError:
        return None
    dated: list[tuple[float, Path]] = []
    for path in files:
        try:
            dated.append((path.stat().st_mtime, path))
        except OSError:
            continue
    dated.sort(key=lambda item: item[0], reverse=True)

    best: CodexSnapshot | None = None
    for mtime, path in dated:
        file_time = datetime.fromtimestamp(mtime, tz=timezone.utc)
        if best is not None and file_time <= best.observed_at:
            break
        snap = _last_snapshot_in_file(path, file_time)
        if snap is not None and (best is None or snap.observed_at > best.observed_at):
            best = snap
    return best


def iter_lines_reverse(path: Path, chunk_size: int = 128 * 1024):
    """Lines from the end of the file. The whole file is read only if the hit is at the start."""
    with path.open("rb") as handle:
        handle.seek(0, 2)
        pos = handle.tell()
        pending = b""
        while pos > 0:
            size = min(chunk_size, pos)
            pos -= size
            handle.seek(pos)
            block = handle.read(size) + pending
            parts = block.split(b"\n")
            pending = parts[0]
            for part in reversed(parts[1:]):
                if part:
                    yield part
        if pending:
            yield pending


def _last_snapshot_in_file(path: Path, fallback_time: datetime) -> CodexSnapshot | None:
    try:
        lines = iter_lines_reverse(path)
    except OSError:
        return None
    for raw in lines:
        if b"token_count" not in raw:
            continue
        if b"rate_limits" not in raw and b"rateLimits" not in raw and b"rate_limit" not in raw:
            continue
        try:
            text = raw.decode("utf-8", errors="replace")
        except UnicodeError:
            continue
        snap = parse_rate_limits_line(text, fallback_time)
        if snap is not None:
            return snap
    return None


def _is_token_count(data: dict) -> bool:
    if data.get("type") == "token_count":
        return True
    payload = data.get("payload")
    return isinstance(payload, dict) and payload.get("type") == "token_count"


def _find_rate_limits(data: object) -> dict | None:
    stack: list[object] = [data]
    while stack:
        current = stack.pop()
        if isinstance(current, dict):
            for name in _RATE_KEYS:
                value = current.get(name)
                if isinstance(value, dict):
                    return value
            stack.extend(value for value in current.values() if isinstance(value, (dict, list)))
        elif isinstance(current, list):
            stack.extend(item for item in current if isinstance(item, (dict, list)))
    return None


def _event_time(data: dict) -> datetime | None:
    found = _time_in(data)
    if found is not None:
        return found
    payload = data.get("payload")
    if isinstance(payload, dict):
        return _time_in(payload)
    return None


def _time_in(data: dict) -> datetime | None:
    for key in _TIME_KEYS:
        if key not in data:
            continue
        parsed = _as_absolute_time(data[key])
        if parsed is not None:
            return parsed
    return None


def _windows_from(blob: dict, observed: datetime) -> tuple[CodexWindow | None, CodexWindow | None]:
    primary: CodexWindow | None = None
    secondary: CodexWindow | None = None
    for key, value in blob.items():
        if not isinstance(value, dict):
            continue
        window = _parse_window(value, observed)
        if window is None:
            continue
        if _is_week(str(key), window.window_minutes):
            if secondary is None:
                secondary = window
        elif primary is None:
            primary = window
    return primary, secondary


def _is_week(key: str | None, minutes: int | None) -> bool:
    if minutes is not None:
        return minutes >= 24 * 60
    if not key:
        return False
    lowered = key.lower()
    return any(token in lowered for token in ("week", "vecka", "secondary", "long"))


def _parse_window(mapping: dict, observed: datetime) -> CodexWindow | None:
    percent = _number(_first(mapping, _PERCENT_KEYS))
    if percent is None or not math.isfinite(percent):
        return None
    minutes_value = _number(_first(mapping, _WINDOW_KEYS))
    minutes = int(minutes_value) if minutes_value is not None and math.isfinite(minutes_value) else None
    resets = _as_absolute_time(_first(mapping, _RESET_AT_KEYS))
    if resets is None:
        seconds = _number(_first(mapping, _RESET_IN_KEYS))
        if seconds is not None and math.isfinite(seconds):
            resets = observed + timedelta(seconds=seconds)
    return CodexWindow(used_percent=percent, window_minutes=minutes, resets_at=resets)


def _first(mapping: dict, keys: tuple[str, ...]) -> object:
    for key in keys:
        if key in mapping and mapping[key] is not None:
            return mapping[key]
    return None


def _number(value: object) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip().replace(",", "."))
        except ValueError:
            return None
    return None


def _as_absolute_time(value: object) -> datetime | None:
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            return None
        return _as_utc(parsed)
    number = _number(value)
    if number is None or not math.isfinite(number):
        return None
    if number > 10_000_000_000:
        number = number / 1000.0
    if number < 1_000_000_000:
        return None
    return datetime.fromtimestamp(number, tz=timezone.utc)


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)
