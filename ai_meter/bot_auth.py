"""Grok Bot login. The same keychain and sand-secrets as grok-usage BotAuthStore."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ai_meter.http_util import HttpError, request_json
from ai_meter.redact import redact

OWN_SERVICE = "com.kdolphin.grok-usage.bot"
ACCESS_ACCOUNT = "cursor-access-token"
REFRESH_ACCOUNT = "cursor-refresh-token"
BOT_SERVICE = "Grok Bot Safe Storage"
BOT_ACCOUNT = "Grok Bot Key"
REFRESH_URL = "https://api2.cursor.sh/auth/exchange_user_api_key"
REFRESH_SKEW = timedelta(minutes=5)
# The keychain can wait on a permission prompt nobody sees (launchd, ssh).
# Without a limit the whole collection pass would hang.
SUBPROCESS_TIMEOUT = 10


class BotAuthError(Exception):
    pass


def secrets_file() -> Path:
    return Path.home() / "Library" / "Application Support" / "Grok Bot" / "sand-secrets.json"


def _security_read(service: str, account: str) -> str:
    try:
        proc = subprocess.run(
            [
                "/usr/bin/security",
                "find-generic-password",
                "-s",
                service,
                "-a",
                account,
                "-w",
            ],
            check=False,
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=SUBPROCESS_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        raise BotAuthError("the keychain did not respond (time limit; is it waiting for a permission prompt?)") from None
    except OSError as exc:
        raise BotAuthError("the keychain cannot be read on this computer") from exc
    if proc.returncode != 0:
        raise BotAuthError("ingen Bot-token i nyckelringen")
    # -w prints only the password. stderr may contain an error, never the token on success.
    text = proc.stdout.decode("utf-8", errors="replace").strip()
    if not text:
        raise BotAuthError("tom Bot-token i nyckelringen")
    return text


def _security_write(account: str, value: str) -> None:
    try:
        proc = subprocess.run(
            [
                "/usr/bin/security",
                "add-generic-password",
                "-U",
                "-s",
                OWN_SERVICE,
                "-a",
                account,
                "-w",
                value,
            ],
            check=False,
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=SUBPROCESS_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        raise BotAuthError("the keychain did not respond while saving (time limit)") from None
    except OSError as exc:
        raise BotAuthError("could not save the refreshed Bot token") from exc
    if proc.returncode != 0:
        raise BotAuthError("could not save the refreshed Bot token")


def jwt_expiry(token: str) -> datetime | None:
    parts = token.split(".")
    if len(parts) < 2:
        return None
    payload = parts[1].replace("-", "+").replace("_", "/")
    payload += "=" * ((4 - len(payload) % 4) % 4)
    try:
        data = base64.b64decode(payload)
        body = json.loads(data.decode("utf-8"))
    except (ValueError, json.JSONDecodeError, UnicodeError):
        return None
    exp = body.get("exp") if isinstance(body, dict) else None
    if isinstance(exp, (int, float)):
        return datetime.fromtimestamp(float(exp), tz=timezone.utc)
    return None


def needs_refresh(token: str) -> bool:
    exp = jwt_expiry(token)
    if exp is None:
        return False
    return exp <= datetime.now(timezone.utc) + REFRESH_SKEW


def decrypt_safe_storage(encrypted_b64: str, password: str) -> str:
    """Electron safeStorage on macOS: v10 + AES-128-CBC, the same as grok-usage."""
    try:
        raw = base64.b64decode(encrypted_b64)
    except ValueError as exc:
        raise BotAuthError("the Bot secret is not base64") from exc
    if len(raw) <= 3 or raw[:3] != b"v10":
        raise BotAuthError("unknown encryption in sand-secrets")
    ciphertext = raw[3:]
    if not ciphertext or len(ciphertext) % 16 != 0:
        raise BotAuthError("trasig Bot-hemlighet")
    key = hashlib.pbkdf2_hmac("sha1", password.encode("utf-8"), b"saltysalt", 1003, 16)
    iv = b" " * 16
    try:
        proc = subprocess.run(
            [
                "openssl",
                "enc",
                "-d",
                "-aes-128-cbc",
                "-K",
                key.hex(),
                "-iv",
                iv.hex(),
            ],
            input=ciphertext,
            check=False,
            capture_output=True,
            timeout=SUBPROCESS_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        raise BotAuthError("openssl did not respond (time limit)") from None
    except OSError as exc:
        raise BotAuthError("openssl is missing; cannot read Grok Bot") from exc
    if proc.returncode != 0 or not proc.stdout:
        raise BotAuthError("kunde inte dekryptera Grok Bot-token")
    try:
        token = proc.stdout.decode("utf-8")
    except UnicodeError as exc:
        raise BotAuthError("dekrypterad Bot-token var inte text") from exc
    if "." not in token:
        raise BotAuthError("the decrypted Bot token looked wrong")
    return token


def load_from_grok_bot_app(path: Path | None = None, *, keychain_read=_security_read) -> str:
    url = path or secrets_file()
    if not url.is_file():
        raise BotAuthError("Grok Bot is not signed in locally")
    try:
        root = json.loads(url.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BotAuthError("sand-secrets.json cannot be read") from exc
    accounts_raw = root.get("cursor-accounts") if isinstance(root, dict) else None
    if not isinstance(accounts_raw, str):
        raise BotAuthError("ingen aktiv Bot-inloggning")
    try:
        accounts_root = json.loads(accounts_raw)
    except json.JSONDecodeError as exc:
        raise BotAuthError("ingen aktiv Bot-inloggning") from exc
    if not isinstance(accounts_root, dict):
        raise BotAuthError("ingen aktiv Bot-inloggning")
    active = accounts_root.get("active")
    accounts = accounts_root.get("accounts")
    if not isinstance(active, str) or not active or not isinstance(accounts, dict):
        raise BotAuthError("ingen aktiv Bot-inloggning")
    account = accounts.get(active)
    if not isinstance(account, dict):
        raise BotAuthError("ingen aktiv Bot-inloggning")
    encrypted = account.get("cursor-access-token")
    if not isinstance(encrypted, str) or not encrypted:
        raise BotAuthError("ingen aktiv Bot-inloggning")
    password = keychain_read(BOT_SERVICE, BOT_ACCOUNT)
    return decrypt_safe_storage(encrypted, password)


def _extract_tokens(payload: object) -> tuple[str, str | None]:
    if not isinstance(payload, dict):
        raise BotAuthError("unexpected response while refreshing the Bot token")
    access = payload.get("accessToken") or payload.get("access_token") or payload.get("token") or ""
    if not isinstance(access, str) or not access.strip():
        raise BotAuthError("Bot refresh returned no token")
    refresh = payload.get("refreshToken") or payload.get("refresh_token")
    refresh_s = refresh.strip() if isinstance(refresh, str) and refresh.strip() else None
    return access.strip(), refresh_s


def refresh_own(keychain_read=_security_read, keychain_write=_security_write) -> str:
    try:
        bearer = keychain_read(OWN_SERVICE, REFRESH_ACCOUNT)
    except BotAuthError:
        bearer = keychain_read(OWN_SERVICE, ACCESS_ACCOUNT)
    try:
        payload = request_json(
            REFRESH_URL,
            method="POST",
            headers={
                "Authorization": f"Bearer {bearer}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": "grok-usage-menubar",
            },
            body=b"{}",
            timeout=12,
        )
    except HttpError as exc:
        raise BotAuthError(f"could not refresh the Bot token ({redact(str(exc))})") from None
    access, refresh = _extract_tokens(payload)
    keychain_write(ACCESS_ACCOUNT, access)
    if refresh:
        keychain_write(REFRESH_ACCOUNT, refresh)
    return access


def load_valid_access_token(
    *,
    secrets_path: Path | None = None,
    keychain_read=_security_read,
    keychain_write=_security_write,
) -> str:
    own = ""
    try:
        own = keychain_read(OWN_SERVICE, ACCESS_ACCOUNT)
    except BotAuthError:
        own = ""
    if own and "." in own and not needs_refresh(own):
        return own
    if own:
        try:
            return refresh_own(keychain_read, keychain_write)
        except BotAuthError:
            if "." in own:
                return own
    try:
        local = load_from_grok_bot_app(secrets_path, keychain_read=keychain_read)
    except BotAuthError:
        local = ""
    if local:
        return local
    raise BotAuthError("Grok Bot is not signed in (grok-usage or Grok Bot)")


def keychain_available() -> bool:
    return os.path.isfile("/usr/bin/security") or _which("security")


def _which(name: str) -> bool:
    from shutil import which

    return which(name) is not None
