"""Display names. No network.

These tables only supply nicer names. Unknown line items are still shown, with a
name derived from the key (GrokNyTjanst becomes "Ny Tjanst").
"""

from __future__ import annotations

import re

_PRODUCTS = {
    "GrokBuild": "Build",
    "GrokAppBuilder": "App Builder",
    "GrokChat": "Chat",
    "GrokImagine": "Imagine",
    "GrokVoice": "Voice",
    "GrokAPI": "API",
    "API": "API",
    "Api": "API",
}

_PLANS = {
    "GrokPro": "SuperGrok",
    "GrokProPlus": "SuperGrok Plus",
    "SuperGrokPlus": "SuperGrok Plus",
    "SuperGrokHeavy": "SuperGrok Heavy",
    "GrokPlus": "SuperGrok Plus",
    "GrokHeavy": "SuperGrok Heavy",
    "GrokLite": "SuperGrok Lite",
}


def source_label(source: str) -> str:
    if source == "supergrok":
        return "SuperGrok"
    if source == "grok-bot":
        return "Grok Bot"
    if source == "codex:5h":
        return "Codex 5 h"
    if source == "codex:vecka":
        return "Codex week"
    if source == "codex":
        return "Codex"
    if source.startswith("supergrok:"):
        product = source.split(":", 1)[1]
        return _PRODUCTS.get(product) or product_name(product)
    return source


def product_name(key: str) -> str:
    """Readable name from an unknown product key, with no per-service special cases."""
    text = key.strip()
    if text.startswith("Grok") and len(text) > 4:
        text = text[4:]
    text = text.replace("_", " ").replace("-", " ")
    text = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", text)
    text = " ".join(text.split())
    return text or key


def source_sort_key(source: str) -> tuple[int, str]:
    """SuperGrok first, then every line item (including unknown ones), then the rest."""
    order = {
        "supergrok": 0,
        "grok-bot": 2,
        "codex:5h": 3,
        "codex:vecka": 4,
    }
    if source.startswith("supergrok:"):
        return (1, source_label(source).lower())
    return (order.get(source, 10), source)


def plan_label(tier: str | None) -> str | None:
    if not tier:
        return None
    if tier in _PLANS:
        return _PLANS[tier]
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", tier)


# Fixed colors, one per known source. Unknown sources are ink grey.
# Dark-mode variants are lighter so the lines show on a dark background.
COLORS = {
    "supergrok": "#0f6e6e",
    "supergrok:GrokBuild": "#b45309",
    "supergrok:GrokChat": "#1d4e89",
    "supergrok:GrokImagine": "#7c5c2e",
    "supergrok:GrokAppBuilder": "#3f6212",
    "grok-bot": "#6b3f69",
    "codex:5h": "#0e7490",
    "codex:vecka": "#9f1239",
}
DARK_COLORS = {
    "supergrok": "#6fa8a0",
    "supergrok:GrokBuild": "#fdba74",
    "supergrok:GrokChat": "#7dd3fc",
    "supergrok:GrokImagine": "#f0d0a0",
    "supergrok:GrokAppBuilder": "#bef264",
    "grok-bot": "#f0abfc",
    "codex:5h": "#67e8f9",
    "codex:vecka": "#fda4af",
}
UNKNOWN_LIGHT = "#57534e"
UNKNOWN_DARK = "#e7e5e4"


def color_for(source: str) -> str:
    return COLORS.get(source, UNKNOWN_LIGHT)


def series_class(source: str) -> str:
    """CSS class for a source. Unknown sources share a class so the theme can recolor them."""
    if source not in COLORS:
        return "s-unknown"
    slug = "".join(ch.lower() if ch.isalnum() else "-" for ch in source)
    return "s-" + slug
