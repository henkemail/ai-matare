"""Grok Bot-kvot. Samma användningsanrop som BotUsageFetcher i kDolphin/grok-usage.

Procent och återställning kommer från GetSandUsageStatus. grok-usage gör även
tre valfria anrop för på-köpet-saldo och åtkomststatus. De ändrar inte
procenten, så mätaren hoppar över dem för att hålla körningen kort.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from ai_matare.http_util import HttpError, request_json
from ai_matare.redact import redact

USAGE_URL = "https://api2.cursor.sh/aiserver.v1.DashboardService/GetSandUsageStatus"


class BotUsageError(Exception):
    def __init__(self, message: str, unauthorized: bool = False) -> None:
        super().__init__(message)
        self.unauthorized = unauthorized


@dataclass
class BotSnapshot:
    used_percent: float
    period_end: datetime | None
    plan_label: str | None


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return None
    return None


def _parse_date(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def parse_usage(payload: Any) -> BotSnapshot:
    if not isinstance(payload, dict):
        raise BotUsageError("oväntat Bot-svar")
    percent = _number(payload.get("usagePercent"))
    if percent is None:
        if payload.get("currentPeriodStart") is not None or payload.get("nextResetTimestampUtc") is not None:
            percent = 0.0
        else:
            raise BotUsageError("Bot-svaret saknar användningsprocent")
    plan = payload.get("grokPlanLabel")
    return BotSnapshot(
        used_percent=percent,
        period_end=_parse_date(payload.get("nextResetTimestampUtc")),
        plan_label=plan if isinstance(plan, str) and plan else None,
    )


def fetch_bot_usage(token: str) -> BotSnapshot:
    try:
        payload = request_json(
            USAGE_URL,
            method="POST",
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
                "Content-Type": "application/json",
                "Connect-Protocol-Version": "1",
                "User-Agent": "grok-usage-menubar",
            },
            body=b"{}",
            timeout=12,
        )
    except HttpError as exc:
        raise BotUsageError(redact(str(exc)), unauthorized=exc.status in (401, 403)) from None
    return parse_usage(payload)
