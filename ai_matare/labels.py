"""Visningsnamn. Inga nätverk."""

from __future__ import annotations

_PRODUCTS = {
    "GrokBuild": "Build",
    "GrokAppBuilder": "AppBuilder",
    "GrokChat": "Chatt",
    "GrokImagine": "Imagine",
    "GrokVoice": "Röst",
    "GrokAPI": "API",
    "API": "API",
    "Api": "API",
}

_PLANS = {
    "GrokPro": "SuperGrok",
    "GrokProPlus": "SuperGrok Plus",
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
        return "Codex vecka"
    if source == "codex":
        return "Codex"
    if source.startswith("supergrok:"):
        product = source.split(":", 1)[1]
        return _PRODUCTS.get(product, product.replace("Grok", "") or product)
    return source


def source_sort_key(source: str) -> tuple[int, str]:
    order = {
        "supergrok": 0,
        "grok-bot": 1,
        "codex:5h": 2,
        "codex:vecka": 3,
    }
    return (order.get(source, 10), source)


def plan_label(tier: str | None) -> str | None:
    if not tier:
        return None
    return _PLANS.get(tier, tier)


# Fasta färger, högst en per känd källa. Okända blir bläckgrå.
# Mörka varianter är ljusare så att linjerna syns på mörk bakgrund.
COLORS = {
    "supergrok": "#0f6e6e",
    "supergrok:GrokBuild": "#b45309",
    "supergrok:GrokChat": "#1d4e89",
    "supergrok:GrokImagine": "#7c5c2e",
    "grok-bot": "#6b3f69",
    "codex:5h": "#0e7490",
    "codex:vecka": "#9f1239",
}
DARK_COLORS = {
    "supergrok": "#5eead4",
    "supergrok:GrokBuild": "#fdba74",
    "supergrok:GrokChat": "#7dd3fc",
    "supergrok:GrokImagine": "#f0d0a0",
    "grok-bot": "#f0abfc",
    "codex:5h": "#67e8f9",
    "codex:vecka": "#fda4af",
}
UNKNOWN_LIGHT = "#57534e"
UNKNOWN_DARK = "#e7e5e4"


def color_for(source: str) -> str:
    return COLORS.get(source, UNKNOWN_LIGHT)


def series_class(source: str) -> str:
    """CSS-klass för en källa. Okända delar klass så att temat kan byta färg."""
    if source not in COLORS:
        return "s-okand"
    slug = "".join(ch.lower() if ch.isalnum() else "-" for ch in source)
    return "s-" + slug
