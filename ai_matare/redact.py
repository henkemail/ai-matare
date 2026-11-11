"""Tar bort token-liknande text innan något skrivs till logg eller databas."""

from __future__ import annotations

import re

_JWT = re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}(?:\.[A-Za-z0-9_-]+)?")
_BEARER = re.compile(r"(?i)bearer\s+\S+")
_ASSIGNED = re.compile(
    r"(?i)\b(access_token|refresh_token|id_token|key|password|cookie)\b\s*[:=]\s*\S+"
)


def redact(text: str, limit: int = 180) -> str:
    if not text:
        return ""
    cleaned = _JWT.sub("[token]", text)
    cleaned = _BEARER.sub("Bearer [token]", cleaned)
    cleaned = _ASSIGNED.sub(r"\1=[hemligt]", cleaned)
    cleaned = cleaned.replace("\r", " ").replace("\n", " ")
    return cleaned[:limit]
