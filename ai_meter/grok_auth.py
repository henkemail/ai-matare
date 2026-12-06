"""SuperGrok login, the same file and refresh as kDolphin/grok-usage AuthStore."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from ai_meter.http_util import HttpError, request_json
from ai_meter.redact import redact

# Public OAuth client id used by the Grok Build CLI and grok-usage. Not a secret.
OIDC_CLIENT_ID = "b1a00492-073a-47ea-816f-4c329264a828"
OIDC_ISSUER = "https://auth.x.ai"
TOKEN_URL = "https://auth.x.ai/oauth2/token"
REFRESH_LEEWAY = timedelta(minutes=5)


class GrokAuthError(Exception):
    pass


@dataclass
class GrokCredential:
    scope_key: str
    entry: dict[str, Any]
    access_token: str
    refresh_token: str | None
    client_id: str | None
    expires_at: datetime | None

    def needs_refresh(self) -> bool:
        if self.expires_at is None:
            return False
        return self.expires_at <= datetime.now(timezone.utc) + REFRESH_LEEWAY


def grok_home() -> Path:
    custom = os.environ.get("GROK_HOME", "").strip()
    if custom:
        return Path(custom)
    return Path.home() / ".grok"


def auth_file() -> Path:
    return grok_home() / "auth.json"


def _parse_date(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    text = value.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def load_credential(path: Path | None = None) -> GrokCredential:
    url = path or auth_file()
    if not url.is_file():
        raise GrokAuthError(f"missing {url.name} (sign in with grok once)")
    try:
        root = json.loads(url.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise GrokAuthError("auth.json cannot be read") from exc
    if not isinstance(root, dict):
        raise GrokAuthError("auth.json has an unexpected format")

    best_score = -1
    best: tuple[str, dict[str, Any]] | None = None
    for scope, value in root.items():
        if not isinstance(value, dict):
            continue
        key = value.get("key") if isinstance(value.get("key"), str) else ""
        refresh = value.get("refresh_token") if isinstance(value.get("refresh_token"), str) else ""
        if not key and not refresh:
            continue
        score = 0
        if "auth.x.ai" in str(scope):
            score += 10
        if value.get("auth_mode") == "oidc":
            score += 5
        if refresh:
            score += 3
        if key:
            score += 1
        if value.get("expires_at") is not None:
            score += 1
        if score > best_score:
            best_score = score
            best = (str(scope), value)
    if best is None:
        raise GrokAuthError("no usable SuperGrok token in auth.json")
    scope_key, entry = best
    token = entry.get("key") if isinstance(entry.get("key"), str) else ""
    refresh = entry.get("refresh_token") if isinstance(entry.get("refresh_token"), str) else None
    client = entry.get("oidc_client_id") if isinstance(entry.get("oidc_client_id"), str) else None
    return GrokCredential(
        scope_key=scope_key,
        entry=dict(entry),
        access_token=token,
        refresh_token=refresh,
        client_id=client,
        expires_at=_parse_date(entry.get("expires_at")),
    )


def _write_entry(scope_key: str, entry: dict[str, Any], path: Path | None = None) -> None:
    url = path or auth_file()
    if url.is_file():
        try:
            root = json.loads(url.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise GrokAuthError("kunde inte uppdatera auth.json") from exc
        if not isinstance(root, dict):
            raise GrokAuthError("auth.json has an unexpected format")
    else:
        root = {}
    root[scope_key] = entry
    url.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(root, indent=2, sort_keys=True).encode("utf-8")
    tmp = url.with_suffix(url.suffix + ".tmp")
    tmp.write_bytes(payload)
    os.chmod(tmp, 0o600)
    os.replace(tmp, url)
    os.chmod(url, 0o600)


def refresh_credential(cred: GrokCredential, path: Path | None = None) -> GrokCredential:
    if not cred.refresh_token:
        raise GrokAuthError("no refresh token; run grok once")
    client_id = cred.client_id or OIDC_CLIENT_ID
    try:
        payload = request_json(
            TOKEN_URL,
            method="POST",
            headers={
                "Accept": "application/json",
                "User-Agent": "grok-usage-menubar",
            },
            form={
                "grant_type": "refresh_token",
                "refresh_token": cred.refresh_token,
                "client_id": client_id,
            },
            timeout=20,
        )
    except HttpError as exc:
        raise GrokAuthError(f"could not refresh the SuperGrok token ({redact(str(exc))})") from None
    if not isinstance(payload, dict):
        raise GrokAuthError("unexpected response while refreshing the token")
    access = payload.get("access_token")
    if not isinstance(access, str) or not access:
        raise GrokAuthError("token refresh returned no access token")
    entry = dict(cred.entry)
    entry["key"] = access
    new_refresh = payload.get("refresh_token")
    if isinstance(new_refresh, str) and new_refresh:
        entry["refresh_token"] = new_refresh
    expires_in = payload.get("expires_in")
    expires_at = cred.expires_at
    if isinstance(expires_in, (int, float)):
        expires_at = datetime.now(timezone.utc) + timedelta(seconds=float(expires_in))
        entry["expires_at"] = _iso(expires_at)
    _write_entry(cred.scope_key, entry, path)
    return GrokCredential(
        scope_key=cred.scope_key,
        entry=entry,
        access_token=access,
        refresh_token=entry.get("refresh_token") if isinstance(entry.get("refresh_token"), str) else None,
        client_id=client_id,
        expires_at=expires_at,
    )


def load_valid_credential(path: Path | None = None) -> GrokCredential:
    cred = load_credential(path)
    if cred.needs_refresh() or not cred.access_token:
        cred = refresh_credential(cred, path)
    if not cred.access_token:
        raise GrokAuthError("tom access-token")
    return cred
