"""SuperGrok quota. The same call as UsageFetcher in kDolphin/grok-usage."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from ai_meter.http_util import HttpError, request_json
from ai_meter.redact import redact

# Hard-coded in grok-usage UsageFetcher.swift at commit 4230e46.
CLIENT_VERSION = "0.2.111"
BILLING_URL = "https://cli-chat-proxy.grok.com/v1/billing?format=credits"
USER_URL = "https://cli-chat-proxy.grok.com/v1/user?include=subscription"
SOURCE = "cli-chat-proxy"


class GrokUsageError(Exception):
    def __init__(self, message: str, unauthorized: bool = False) -> None:
        super().__init__(message)
        self.unauthorized = unauthorized


@dataclass
class ProductUsage:
    product: str
    usage_percent: float


@dataclass
class UsageSnapshot:
    used_percent: float
    period_type: str | None
    period_end: datetime | None
    products: list[ProductUsage] = field(default_factory=list)
    plan_tier: str | None = None


def _headers(token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
        "User-Agent": f"xai-grok-cli/{CLIENT_VERSION}",
        "x-grok-client-version": CLIENT_VERSION,
        "x-grok-client-mode": "cli",
        "x-grok-client-identifier": "grok-usage-menubar",
    }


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


def _cents(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, dict):
        return _cents(value.get("val"))
    return None


def _parse_date(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    text = value.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    return dt


def _parse_products(raw_products: Any) -> list[ProductUsage]:
    """Every line item the API sends, whatever the name. A missing percent means 0."""
    products: list[ProductUsage] = []
    if not isinstance(raw_products, list):
        return products
    for item in raw_products:
        if not isinstance(item, dict) or not isinstance(item.get("product"), str):
            continue
        name = item["product"].strip()
        if not name:
            continue
        products.append(ProductUsage(product=name, usage_percent=_number(item.get("usagePercent")) or 0.0))
    products.sort(key=lambda row: row.usage_percent, reverse=True)
    return products


def parse_billing(payload: Any) -> UsageSnapshot:
    if not isinstance(payload, dict):
        raise GrokUsageError("unexpected quota response")
    config = payload.get("config")
    if not isinstance(config, dict):
        raise GrokUsageError("kvotsvaret saknar config")

    period_type = None
    period_start = None
    period_end = None
    current = config.get("currentPeriod")
    if isinstance(current, dict):
        if isinstance(current.get("type"), str):
            period_type = current["type"]
        period_start = _parse_date(current.get("start"))
        period_end = _parse_date(current.get("end"))
    if period_start is None:
        period_start = _parse_date(config.get("billingPeriodStart"))
    if period_end is None:
        period_end = _parse_date(config.get("billingPeriodEnd"))

    products = _parse_products(config.get("productUsage"))

    # The total comes straight from the API. If it is missing, the sum of every line item is used.
    percent = _number(config.get("creditUsagePercent"))
    if percent is None and products:
        percent = min(100.0, sum(item.usage_percent for item in products))
    if percent is None:
        if period_start is not None or period_end is not None or current is not None:
            percent = 0.0
        else:
            monthly = _cents(config.get("monthlyLimit"))
            used_raw = config.get("used")
            if used_raw is None and isinstance(config.get("usage"), dict):
                used_raw = config["usage"].get("totalUsed")
            used = _cents(used_raw)
            if monthly and used is not None and monthly > 0:
                percent = min(100.0, used / monthly * 100.0)
            else:
                raise GrokUsageError("the quota response has no usage percent")

    return UsageSnapshot(
        used_percent=percent,
        period_type=period_type,
        period_end=period_end,
        products=products,
    )


def fetch_usage(token: str) -> UsageSnapshot:
    try:
        payload = request_json(BILLING_URL, headers=_headers(token), timeout=12)
    except HttpError as exc:
        raise GrokUsageError(redact(str(exc)), unauthorized=exc.status in (401, 403)) from None
    return parse_billing(payload)


def fetch_plan_tier(token: str) -> str | None:
    """Optional enrichment. Errors are ignored, as in grok-usage."""
    try:
        payload = request_json(USER_URL, headers=_headers(token), timeout=12)
    except HttpError:
        return None
    if isinstance(payload, dict) and isinstance(payload.get("subscriptionTier"), str):
        tier = payload["subscriptionTier"].strip()
        return tier or None
    return None
