"""Visningsnamn. Inga nätverk."""

from __future__ import annotations

_PRODUCTS = {
    "GrokBuild": "Build",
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
    if source.startswith("supergrok:"):
        product = source.split(":", 1)[1]
        return _PRODUCTS.get(product, product.replace("Grok", "") or product)
    return source


def plan_label(tier: str | None) -> str | None:
    if not tier:
        return None
    return _PLANS.get(tier, tier)


# Fasta färger, högst en per känd källa. Okända blir bläckgrå.
COLORS = {
    "supergrok": "#0f6e6e",
    "supergrok:GrokBuild": "#b45309",
    "supergrok:GrokChat": "#1d4e89",
    "supergrok:GrokImagine": "#7c5c2e",
    "grok-bot": "#6b3f69",
}


def color_for(source: str) -> str:
    return COLORS.get(source, "#57534e")
