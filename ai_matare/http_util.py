"""Litet HTTP-anrop utan omdirigering, så en token inte följer med till en annan värd."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from ai_matare.redact import redact


class HttpError(Exception):
    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        raise HttpError(f"oväntad omdirigering ({code}), avbruten", status=code)


def request_json(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body: bytes | None = None,
    timeout: float = 12,
    form: dict[str, str] | None = None,
) -> Any:
    data = body
    hdrs = dict(headers or {})
    if form is not None:
        from urllib.parse import urlencode

        data = urlencode(form).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/x-www-form-urlencoded")
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read()
            status = getattr(resp, "status", 200)
    except HttpError:
        raise
    except urllib.error.HTTPError as exc:
        snippet = ""
        try:
            snippet = exc.read().decode("utf-8", errors="replace")
        except Exception:
            snippet = ""
        raise HttpError(
            f"HTTP {exc.code}: {redact(snippet)}",
            status=exc.code,
        ) from None
    except urllib.error.URLError as exc:
        raise HttpError(f"nätverk: {redact(str(exc.reason))}") from None
    except TimeoutError:
        raise HttpError("tidsgräns") from None

    if status in (401, 403):
        raise HttpError("saknar behörighet", status=status)
    if not 200 <= status < 300:
        raise HttpError(f"HTTP {status}", status=status)
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise HttpError("svaret var inte JSON") from exc
