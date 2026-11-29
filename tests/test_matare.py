"""Enhetstester utan nätverk och utan riktiga token."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from urllib.parse import unquote
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from io import StringIO
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ai_matare.aggregate import buckets  # noqa: E402
from ai_matare.bot_auth import decrypt_safe_storage  # noqa: E402
from ai_matare.bot_usage import parse_usage  # noqa: E402
from ai_matare.codex_usage import latest_snapshot, parse_rate_limits_line  # noqa: E402
from ai_matare.collect import collect_codex, demo  # noqa: E402
from ai_matare.db import Row, connect, insert_row, load_rows  # noqa: E402
from ai_matare.grok_auth import load_credential  # noqa: E402
from ai_matare.grok_usage import parse_billing  # noqa: E402
from ai_matare.labels import COLORS, DARK_COLORS, UNKNOWN_DARK, UNKNOWN_LIGHT, source_label  # noqa: E402
from ai_matare.prognos import femtimmarsprognoser, prognoser  # noqa: E402
from ai_matare.redact import redact  # noqa: E402
from ai_matare.report import DARK_THEME, LIGHT_THEME, favicon_href, format_tid_kvar, render  # noqa: E402
from matare import main  # noqa: E402


class RedactTest(unittest.TestCase):
    def test_jwt_tas_bort(self) -> None:
        token = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxIn0.signaturevalue"
        text = redact(f"Authorization: Bearer {token} och access_token={token}")
        self.assertNotIn("eyJ", text)
        self.assertNotIn("signaturevalue", text)


class BillingParseTest(unittest.TestCase):
    def test_produktuppdelning(self) -> None:
        snap = parse_billing(
            {
                "config": {
                    "creditUsagePercent": 42,
                    "currentPeriod": {
                        "type": "USAGE_PERIOD_TYPE_WEEKLY",
                        "start": "2026-11-09T00:00:00Z",
                        "end": "2026-11-16T00:00:00Z",
                    },
                    "productUsage": [
                        {"product": "GrokBuild", "usagePercent": 30},
                        {"product": "GrokChat", "usagePercent": 12},
                    ],
                }
            }
        )
        self.assertEqual(snap.used_percent, 42)
        self.assertEqual([item.product for item in snap.products], ["GrokBuild", "GrokChat"])
        self.assertIsNotNone(snap.period_end)

    def test_saknad_procent_ar_noll_nar_period_finns(self) -> None:
        snap = parse_billing({"config": {"currentPeriod": {"type": "USAGE_PERIOD_TYPE_WEEKLY"}}})
        self.assertEqual(snap.used_percent, 0)

    def test_bot_noll_om_faltet_saknas_men_period_finns(self) -> None:
        snap = parse_usage({"currentPeriodStart": "2026-11-09T00:00:00Z", "grokPlanLabel": "SuperGrok"})
        self.assertEqual(snap.used_percent, 0)
        self.assertEqual(snap.plan_label, "SuperGrok")


class AuthFileTest(unittest.TestCase):
    def test_valjer_xai_posten(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "auth.json"
            path.write_text(
                json.dumps(
                    {
                        "other": {"key": "nej", "refresh_token": "a"},
                        "https://auth.x.ai::b1a00492-073a-47ea-816f-4c329264a828": {
                            "key": "ja-token",
                            "refresh_token": "refresh",
                            "auth_mode": "oidc",
                            "expires_at": "2026-11-11T18:00:00Z",
                        },
                    }
                ),
                encoding="utf-8",
            )
            cred = load_credential(path)
            self.assertEqual(cred.access_token, "ja-token")
            self.assertIn("auth.x.ai", cred.scope_key)


class DecryptTest(unittest.TestCase):
    def test_roundtrip_som_electron_v10(self) -> None:
        import hashlib

        password = "test-password"
        key = hashlib.pbkdf2_hmac("sha1", password.encode(), b"saltysalt", 1003, 16)
        iv = b" " * 16
        plain = b"header.payload.sig"
        proc = subprocess.run(
            ["openssl", "enc", "-aes-128-cbc", "-K", key.hex(), "-iv", iv.hex()],
            input=plain,
            check=True,
            capture_output=True,
        )
        blob = __import__("base64").b64encode(b"v10" + proc.stdout).decode()
        self.assertEqual(decrypt_safe_storage(blob, password), "header.payload.sig")


class AggregateTest(unittest.TestCase):
    def test_aterstallning_raknas_inte_som_negativ_forbrukning(self) -> None:
        start = datetime(2026, 11, 10, 8, 0, tzinfo=timezone.utc)
        rows = [
            Row(start, "supergrok", 80, None, None, None, None, True, None),
            Row(start + timedelta(hours=2), "supergrok", 90, None, None, None, None, True, None),
            Row(start + timedelta(hours=3), "supergrok", 5, None, None, None, None, True, None),
            Row(start + timedelta(hours=4), "supergrok", 8, None, None, None, None, True, None),
        ]
        day = buckets(rows, "dag")
        self.assertEqual(len(day), 1)
        self.assertEqual(day[0].aterstallningar, 1)
        self.assertAlmostEqual(day[0].forbrukning, 10 + 5 + 3)


class ReportTest(unittest.TestCase):
    def test_demo_har_minst_tva_punkter_och_ingen_extern_resurs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "matare.sqlite"
            html_path = Path(tmp) / "rapport.html"
            demo(db_path=db_path, html_path=html_path, now=datetime(2026, 11, 11, 12, 0, tzinfo=timezone.utc))
            conn = connect(db_path)
            try:
                rows = load_rows(conn)
            finally:
                conn.close()
            self.assertGreaterEqual(len(rows), 2)
            sources = {row.kalla for row in rows}
            self.assertIn("supergrok", sources)
            self.assertIn("grok-bot", sources)
            self.assertIn("supergrok:GrokBuild", sources)
            text = html_path.read_text(encoding="utf-8")
            self.assertIn("Exempeldata", text)
            self.assertNotIn("http://", text)
            self.assertNotIn("https://", text)
            self.assertNotIn("eyJ", text)
            page = render(rows, demo=True)
            self.assertIn("<svg", page)
            self.assertIn("Förbrukning per vecka", page)
            self.assertIn("Förbrukning per månad", page)


def _kanal(value: int) -> float:
    channel = value / 255
    if channel <= 0.04045:
        return channel / 12.92
    return ((channel + 0.055) / 1.055) ** 2.4


def _luminans(farg: str) -> float:
    raw = farg.lstrip("#")
    red, green, blue = int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16)
    return 0.2126 * _kanal(red) + 0.7152 * _kanal(green) + 0.0722 * _kanal(blue)


def _kontrast(a: str, b: str) -> float:
    left, right = _luminans(a), _luminans(b)
    ljus, mork = max(left, right), min(left, right)
    return (ljus + 0.05) / (mork + 0.05)


class TemaTest(unittest.TestCase):
    def test_css_foljer_prefers_color_scheme(self) -> None:
        now = datetime(2026, 11, 11, 12, tzinfo=timezone.utc)
        rows = [
            Row(now - timedelta(hours=2), "supergrok", 10, None, None, None, "USAGE_PERIOD_TYPE_WEEKLY", True, None),
            Row(now, "supergrok", 14, None, None, None, "USAGE_PERIOD_TYPE_WEEKLY", True, None),
            Row(now, "okand-kalla", 8, None, None, None, "USAGE_PERIOD_TYPE_WEEKLY", True, None),
        ]
        page = render(rows, now=now)
        self.assertIn("prefers-color-scheme: dark", page)
        self.assertIn("color-scheme: light dark", page)
        self.assertIn("var(--paper)", page)
        self.assertIn("var(--ink)", page)
        self.assertIn("var(--chart)", page)
        self.assertLess(page.find("color-scheme: light dark"), page.find("prefers-color-scheme: dark"))
        dark_at = page.find("prefers-color-scheme: dark")
        self.assertLess(dark_at, page.find("--paper: #141210"))
        self.assertLess(dark_at, page.find("--ink: #f6f1e7"))
        self.assertIn("chart-bg", page)
        self.assertIn("s-supergrok", page)
        self.assertIn("s-okand", page)
        self.assertNotIn("fill='#f7f3ea'", page)
        self.assertNotIn('fill="#f7f3ea"', page)
        self.assertNotIn("stroke='#e4dccb'", page)
        self.assertNotIn("http://", page)
        self.assertNotIn("https://", page)

    def test_bada_lagena_har_lasbar_kontrast(self) -> None:
        for theme in (LIGHT_THEME, DARK_THEME):
            self.assertGreaterEqual(_kontrast(theme["ink"], theme["paper"]), 4.5)
            self.assertGreaterEqual(_kontrast(theme["ink"], theme["card"]), 4.5)
            self.assertGreaterEqual(_kontrast(theme["muted"], theme["paper"]), 4.5)
            self.assertGreaterEqual(_kontrast(theme["muted"], theme["card"]), 4.5)
            self.assertGreaterEqual(_kontrast(theme["bad"], theme["card"]), 4.5)
            self.assertGreaterEqual(_kontrast(theme["banner-ink"], theme["banner-bg"]), 4.5)
            self.assertGreaterEqual(_kontrast(theme["accent"], theme["bar-track"]), 3.0)
            self.assertGreaterEqual(_kontrast(theme["ok"], theme["chart"]), 3.0)
            self.assertGreaterEqual(_kontrast(theme["over"], theme["chart"]), 3.0)
            self.assertGreaterEqual(_kontrast(theme["tak"], theme["chart"]), 3.0)
            self.assertGreaterEqual(_kontrast(theme["ok-ink"], theme["ok-bg"]), 4.5)
            self.assertGreaterEqual(_kontrast(theme["over-ink"], theme["over-bg"]), 4.5)
        for color in list(COLORS.values()) + [UNKNOWN_LIGHT]:
            self.assertGreaterEqual(_kontrast(color, LIGHT_THEME["chart"]), 3.0)
        for color in list(DARK_COLORS.values()) + [UNKNOWN_DARK]:
            self.assertGreaterEqual(_kontrast(color, DARK_THEME["chart"]), 3.0)


class FaviconTest(unittest.TestCase):
    def test_favicon_ar_inbaddad_svg_matare(self) -> None:
        href = favicon_href()
        self.assertTrue(href.startswith("data:image/svg+xml,"))
        svg = unquote(href.removeprefix("data:image/svg+xml,"))
        self.assertIn("<svg", svg)
        self.assertIn("viewBox='0 0 16 16'", svg)
        self.assertIn("<circle", svg)
        self.assertIn("stroke-linecap='round'", svg)
        page = render([], now=datetime(2026, 11, 11, 12, tzinfo=timezone.utc))
        self.assertIn(f'<link rel="icon" type="image/svg+xml" href="{href}">', page)
        self.assertNotIn("http://", page)
        self.assertNotIn("https://", page)
        self.assertNotIn("http://", href)
        self.assertNotIn("https://", href)


def _codex_line(
    *,
    used: float = 4.0,
    week: float = 19.0,
    timestamp: str = "2026-11-11T08:15:30.123Z",
    primary_reset: int = 1794176882,
    week_reset: int = 1794424170,
) -> str:
    return json.dumps(
        {
            "timestamp": timestamp,
            "ordinal": 4,
            "type": "event_msg",
            "payload": {
                "type": "token_count",
                "rate_limits": {
                    "primary": {
                        "used_percent": used,
                        "window_minutes": 300,
                        "resets_at": primary_reset,
                    },
                    "secondary": {
                        "used_percent": week,
                        "window_minutes": 10080,
                        "resets_at": week_reset,
                    },
                },
            },
        }
    )


class CodexLogTest(unittest.TestCase):
    def test_laser_primar_och_sekundar_fran_token_count(self) -> None:
        snap = parse_rate_limits_line(_codex_line())
        self.assertIsNotNone(snap)
        assert snap is not None and snap.primary is not None and snap.secondary is not None
        self.assertEqual(snap.primary.used_percent, 4.0)
        self.assertEqual(snap.primary.window_minutes, 300)
        self.assertEqual(snap.primary.resets_at, datetime.fromtimestamp(1794176882, tz=timezone.utc))
        self.assertEqual(snap.secondary.used_percent, 19.0)
        self.assertEqual(snap.secondary.window_minutes, 10080)
        self.assertEqual(snap.secondary.resets_at, datetime.fromtimestamp(1794424170, tz=timezone.utc))
        self.assertEqual(snap.observed_at, datetime(2026, 11, 11, 8, 15, 30, 123000, tzinfo=timezone.utc))

    def test_tolererar_andra_faltnamn_och_resets_in_seconds(self) -> None:
        line = json.dumps(
            {
                "time": "2026-11-11T08:00:00Z",
                "type": "token_count",
                "rateLimits": {
                    "primaryWindow": {
                        "usedPercent": "10,5",
                        "windowMinutes": 300,
                        "resetsInSeconds": 1800,
                    },
                    "weekly": {
                        "usage_percent": 20,
                        "window_duration_mins": 10080,
                        "resetsAt": 1794424170,
                    },
                },
            }
        )
        snap = parse_rate_limits_line(line)
        self.assertIsNotNone(snap)
        assert snap is not None and snap.primary is not None and snap.secondary is not None
        self.assertEqual(snap.primary.used_percent, 10.5)
        self.assertEqual(snap.primary.resets_at, datetime(2026, 11, 11, 8, 30, tzinfo=timezone.utc))
        self.assertEqual(snap.secondary.used_percent, 20)
        self.assertEqual(snap.secondary.window_minutes, 10080)

    def test_sista_raden_i_nyaste_filen_vinner(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            older = root / "2026" / "11" / "01" / "a.jsonl"
            newer = root / "2026" / "11" / "11" / "b.jsonl"
            older.parent.mkdir(parents=True)
            newer.parent.mkdir(parents=True)
            older.write_text(
                _codex_line(used=80, week=70, timestamp="2026-11-10T12:00:00.000Z") + "\n",
                encoding="utf-8",
            )
            newer.write_text(
                "\n".join(
                    [
                        json.dumps({"type": "event_msg", "payload": {"type": "user_message", "text": "hemlig text"}}),
                        _codex_line(used=1, week=2, timestamp="2026-11-11T07:00:00.000Z"),
                        _codex_line(used=4, week=19, timestamp="2026-11-11T09:00:00.000Z"),
                        json.dumps({"type": "event_msg", "payload": {"type": "agent_message", "text": "annat hemligt"}}),
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            os.utime(older, (1_700_000_000, 1_700_000_000))
            os.utime(newer, (1_800_000_000, 1_800_000_000))
            snap = latest_snapshot(root)
            self.assertIsNotNone(snap)
            assert snap is not None and snap.primary is not None and snap.secondary is not None
            self.assertEqual(snap.primary.used_percent, 4)
            self.assertEqual(snap.secondary.used_percent, 19)
            self.assertNotIn("hemlig", str(snap))

    def test_aldre_fil_anvands_om_den_har_nyare_handelse(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            quiet = root / "ny.jsonl"
            active = root / "gammal.jsonl"
            quiet.write_text(_codex_line(used=1, timestamp="2026-11-10T00:00:00.000Z") + "\n", encoding="utf-8")
            active.write_text(_codex_line(used=33, timestamp="2026-11-10T18:00:00.000Z") + "\n", encoding="utf-8")
            early = datetime(2026, 11, 10, 0, 0, tzinfo=timezone.utc).timestamp()
            later = datetime(2026, 11, 10, 18, 0, tzinfo=timezone.utc).timestamp()
            os.utime(active, (later + 3600, later + 3600))
            os.utime(quiet, (early + 3 * 86400, early + 3 * 86400))
            snap = latest_snapshot(root)
            self.assertIsNotNone(snap)
            assert snap is not None and snap.primary is not None
            self.assertEqual(snap.primary.used_percent, 33)

    def test_saknad_katalog_ger_none(self) -> None:
        missing = Path(tempfile.gettempdir()) / "ai-matare-codex-finns-inte"
        self.assertIsNone(latest_snapshot(missing))

    def test_kallkod_anropar_inte_wham(self) -> None:
        text = (ROOT / "ai_matare" / "codex_usage.py").read_text(encoding="utf-8")
        self.assertNotIn("chatgpt.com", text)
        self.assertNotIn("wham", text)
        self.assertNotIn("auth.json", text)

    def test_kvot_i_meddelande_ignoreras(self) -> None:
        secret = "SUPERHEMLIGT-MEDDELANDE-xyz"
        line = json.dumps(
            {
                "timestamp": "2026-11-11T12:00:00Z",
                "type": "event_msg",
                "payload": {
                    "type": "user_message",
                    "text": f"{secret} token_count rate_limits",
                    "rate_limits": {
                        "primary": {"used_percent": 99, "window_minutes": 300, "resets_at": 1794176882}
                    },
                },
            }
        )
        self.assertIsNone(parse_rate_limits_line(line))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a.jsonl"
            path.write_text(line + "\n" + _codex_line(used=4, week=19) + "\n", encoding="utf-8")
            snap = latest_snapshot(Path(tmp))
            self.assertIsNotNone(snap)
            assert snap is not None and snap.primary is not None
            self.assertEqual(snap.primary.used_percent, 4)
            self.assertNotIn(secret, str(snap))


class CodexInsamlingTest(unittest.TestCase):
    def test_samlar_femtimmar_och_vecka_fran_loggen(self) -> None:
        stamp = "2026-11-11T08:15:30.000Z"
        now = datetime(2026, 11, 11, 10, 20, 30, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "auth.json").write_text('{"access_token":"HEMLIG-AUTH"}', encoding="utf-8")
            log = root / "2026" / "11" / "11" / "a.jsonl"
            log.parent.mkdir(parents=True)
            secret = "SUPERHEMLIGT-MEDDELANDE-xyz"
            log.write_text(
                "\n".join(
                    [
                        json.dumps({"type": "event_msg", "payload": {"type": "user_message", "text": secret}}),
                        _codex_line(used=4, week=19, timestamp=stamp),
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            db_path = root / "matare.sqlite"
            conn = connect(db_path)
            try:
                notes = collect_codex(conn, now, sessions_dir=root)
                conn.commit()
                again = collect_codex(conn, now, sessions_dir=root)
                conn.commit()
                rows = load_rows(conn)
            finally:
                conn.close()
            self.assertEqual(len(rows), 2)
            by_source = {row.kalla: row for row in rows}
            self.assertEqual(set(by_source), {"codex:5h", "codex:vecka"})
            self.assertEqual(by_source["codex:5h"].procent_anvant, 4)
            self.assertEqual(by_source["codex:vecka"].procent_anvant, 19)
            self.assertEqual(by_source["codex:5h"].periodtyp, "5h")
            self.assertEqual(by_source["codex:vecka"].periodtyp, "USAGE_PERIOD_TYPE_WEEKLY")
            self.assertEqual(
                by_source["codex:5h"].tid,
                datetime(2026, 11, 11, 8, 15, 30, tzinfo=timezone.utc),
            )
            self.assertEqual(
                by_source["codex:5h"].aterstallning_tid,
                datetime.fromtimestamp(1794176882, tz=timezone.utc),
            )
            self.assertEqual(
                by_source["codex:vecka"].aterstallning_tid,
                datetime.fromtimestamp(1794424170, tz=timezone.utc),
            )
            self.assertIn("Codex 5 h: 4.0 % använt, dataålder 2 h 5 min", notes)
            self.assertIn("Codex vecka: 19.0 % använt, dataålder 2 h 5 min", again)
            blob = "\n".join(notes + again)
            for row in rows:
                blob += f" {row.fel or ''} {row.plan or ''}"
            self.assertNotIn(secret, blob)
            self.assertNotIn("HEMLIG-AUTH", blob)
            page = render(rows, now=now)
            self.assertIn("Codex 5 h", page)
            self.assertIn("Codex vecka", page)
            self.assertIn("Dataålder 2 h 5 min", page)
            # 5 h-fönstret i loggen återställdes före "nu", så siffran gäller inte längre.
            self.assertIn("Ingen mätning i aktuellt fönster", page)
            self.assertNotIn("96,0 % kvar", page)
            self.assertIn("81,0 % kvar", page)
            self.assertIn("Endast Codex CLI, kan underskatta", page)
            self.assertNotIn("Codex: ingen data än", page)
            self.assertNotIn(secret, page)

    def test_saknad_logg_ger_ingen_data(self) -> None:
        now = datetime(2026, 11, 11, 12, 0, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            conn = connect(Path(tmp) / "matare.sqlite")
            try:
                notes = collect_codex(conn, now, sessions_dir=Path(tmp) / "saknas")
                rows = load_rows(conn)
            finally:
                conn.close()
        self.assertEqual(notes, ["Codex: ingen data än"])
        self.assertEqual(rows, [])
        page = render([], now=now)
        self.assertIn("Codex: ingen data än", page)

    def test_rapport_utan_codex_visar_tomt(self) -> None:
        now = datetime(2026, 11, 11, 12, 0, tzinfo=timezone.utc)
        rows = [Row(now, "supergrok", 10, None, None, None, "USAGE_PERIOD_TYPE_WEEKLY", True, None)]
        page = render(rows, now=now)
        self.assertIn("Codex: ingen data än", page)
        self.assertIn("SuperGrok", page)

    def test_demo_visar_codex_med_dataalder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            html_path = Path(tmp) / "rapport.html"
            demo(
                db_path=Path(tmp) / "matare.sqlite",
                html_path=html_path,
                now=datetime(2026, 11, 11, 12, 0, tzinfo=timezone.utc),
            )
            text = html_path.read_text(encoding="utf-8")
            self.assertIn("Codex 5 h", text)
            self.assertIn("Codex vecka", text)
            self.assertIn("Dataålder 0 min", text)

    def test_manuellt_sparar_vecka_eller_5h(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            previous = os.environ.get("AI_MATARE_HOME")
            os.environ["AI_MATARE_HOME"] = str(home)
            try:
                out = StringIO()
                err = StringIO()
                with redirect_stdout(out), redirect_stderr(err):
                    self.assertEqual(main(["codex-manuell", "19,5", "vecka"]), 0)
                    self.assertEqual(main(["codex-manuell", "8"]), 0)
                    self.assertEqual(main(["codex-manuell", "nej"]), 2)
                    self.assertEqual(main(["codex-manuell", "140", "5h"]), 2)
                    self.assertEqual(main(["codex-manuell", "10", "månad"]), 2)
                self.assertIn("Codex vecka: 19.5 % använt (manuellt)", out.getvalue())
                self.assertIn("Codex 5 h: 8.0 % använt (manuellt)", out.getvalue())
                self.assertIn("Procent ska vara ett tal mellan 0 och 100.", err.getvalue())
                self.assertIn("Fönster ska vara 5h eller vecka.", err.getvalue())
                self.assertNotIn("nej", err.getvalue())
                conn = connect(home / "matare.sqlite")
                try:
                    rows = load_rows(conn)
                finally:
                    conn.close()
                self.assertEqual([row.kalla for row in rows], ["codex:vecka", "codex:5h"])
                self.assertAlmostEqual(rows[0].procent_anvant or 0, 19.5)
                self.assertEqual(rows[0].periodtyp, "USAGE_PERIOD_TYPE_WEEKLY")
                self.assertEqual(rows[1].periodtyp, "5h")
                html = (home / "rapport.html").read_text(encoding="utf-8")
                self.assertIn("Codex vecka", html)
                self.assertIn("Dataålder", html)
                self.assertNotIn("Codex: ingen data än", html)
            finally:
                if previous is None:
                    os.environ.pop("AI_MATARE_HOME", None)
                else:
                    os.environ["AI_MATARE_HOME"] = previous

    def test_senaste_visar_codex_aven_om_tiden_skiljer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            previous = os.environ.get("AI_MATARE_HOME")
            os.environ["AI_MATARE_HOME"] = str(home)
            try:
                conn = connect(home / "matare.sqlite")
                try:
                    insert_row(
                        conn,
                        tid=datetime(2026, 11, 11, 12, 0, tzinfo=timezone.utc),
                        kalla="supergrok",
                        procent_anvant=10,
                        aterstallning_tid=None,
                        plan=None,
                        periodtyp="USAGE_PERIOD_TYPE_WEEKLY",
                        ok=True,
                        fel=None,
                    )
                    insert_row(
                        conn,
                        tid=datetime(2026, 11, 11, 8, 0, tzinfo=timezone.utc),
                        kalla="codex:5h",
                        procent_anvant=4,
                        aterstallning_tid=None,
                        plan=None,
                        periodtyp="5h",
                        ok=True,
                        fel=None,
                    )
                    conn.commit()
                finally:
                    conn.close()
                out = StringIO()
                with redirect_stdout(out):
                    self.assertEqual(main(["senaste"]), 0)
                text = out.getvalue()
                self.assertIn("SuperGrok", text)
                self.assertIn("Codex 5 h", text)
                self.assertIn("dataålder", text)
                self.assertNotIn("Codex: ingen data än", text)
            finally:
                if previous is None:
                    os.environ.pop("AI_MATARE_HOME", None)
                else:
                    os.environ["AI_MATARE_HOME"] = previous

    def test_vagen_laser_inte_auth_wham_eller_hela_loggen(self) -> None:
        files = [
            ROOT / "ai_matare" / "codex_usage.py",
            ROOT / "ai_matare" / "collect.py",
            ROOT / "matare.py",
        ]
        for path in files:
            text = path.read_text(encoding="utf-8")
            lowered = text.lower()
            self.assertNotIn("wham", lowered)
            self.assertNotIn("chatgpt.com", text)
            self.assertNotIn("codex/auth.json", text)
            self.assertNotIn(".codex/auth.json", text)
        usage = (ROOT / "ai_matare" / "codex_usage.py").read_text(encoding="utf-8")
        self.assertNotIn("read_text", usage)
        self.assertNotIn("readlines", usage)
        self.assertNotIn("urlopen", usage)
        self.assertNotIn("request_json", usage)
        self.assertIn("token_count", usage)


def _kvot(
    tid: datetime,
    kalla: str,
    procent: float,
    reset: datetime | None,
    period: str,
    sekunder: int | None = None,
) -> Row:
    return Row(tid, kalla, procent, reset, sekunder, None, period, True, None)


class PrognosTest(unittest.TestCase):
    def test_linje_under_taket(self) -> None:
        start = datetime(2026, 11, 10, tzinfo=timezone.utc)
        reset = start + timedelta(days=6)
        rows = [
            _kvot(start + timedelta(days=day), "supergrok", 10 + 10 * day, reset, "USAGE_PERIOD_TYPE_WEEKLY")
            for day in (0, 1, 2)
        ]
        item = prognoser(rows)[0]
        self.assertEqual(item.kalla, "supergrok")
        self.assertAlmostEqual(item.prognos_procent or 0, 70.0, places=4)
        self.assertAlmostEqual(item.takt_per_timme or 0, 10 / 24, places=4)
        self.assertFalse(item.over_taket)
        self.assertIsNone(item.nar_taket)
        page = render(rows, now=start + timedelta(days=2))
        self.assertIn("Veckoprognos", page)
        self.assertIn("under taket", page)
        self.assertIn("70,0 %", page)
        self.assertIn("linje-ok", page)
        self.assertIn("taklinje", page)
        self.assertIn("100 %", page)
        self.assertIn("prognoslinje", page)
        self.assertNotIn("för lite data", page)
        self.assertNotIn("http://", page)

    def test_exakt_tak_ar_inte_over(self) -> None:
        start = datetime(2026, 11, 10, tzinfo=timezone.utc)
        reset = start + timedelta(days=7)
        rows = [
            _kvot(start + timedelta(days=2), "supergrok", 40, reset, "USAGE_PERIOD_TYPE_WEEKLY"),
            _kvot(start + timedelta(days=3, hours=12), "supergrok", 50, reset, "USAGE_PERIOD_TYPE_WEEKLY"),
        ]
        item = prognoser(rows)[0]
        self.assertAlmostEqual(item.prognos_procent or 0, 100.0, places=4)
        self.assertFalse(item.over_taket)
        self.assertIsNone(item.nar_taket)
        page = render(rows, now=start + timedelta(days=2))
        self.assertIn("på taket", page)
        self.assertIn("linje-ok", page)
        self.assertNotIn("över taket", page)

    def test_linje_over_taket_ger_tidpunkt(self) -> None:
        start = datetime(2026, 11, 10, tzinfo=timezone.utc)
        reset = start + timedelta(days=7)
        rows = [
            _kvot(start + timedelta(days=1), "grok-bot", 40, reset, "USAGE_PERIOD_TYPE_WEEKLY"),
            _kvot(start + timedelta(days=2), "grok-bot", 50, reset, "USAGE_PERIOD_TYPE_WEEKLY"),
        ]
        item = prognoser(rows)[0]
        self.assertAlmostEqual(item.prognos_procent or 0, 175.0, places=4)
        self.assertTrue(item.over_taket)
        self.assertIsNotNone(item.nar_taket)
        assert item.nar_taket is not None
        self.assertAlmostEqual(item.nar_taket.timestamp(), (start + timedelta(days=4)).timestamp(), places=3)
        page = render(rows, now=start + timedelta(days=2))
        self.assertIn("över taket", page)
        self.assertIn("175,0 %", page)
        self.assertIn("Taket nås", page)
        self.assertIn(item.nar_taket.astimezone().strftime("%Y-%m-%d %H:%M"), page)
        self.assertIn("linje-over", page)
        self.assertIn("dot-over", page)
        self.assertNotIn("för lite data", page)

    def test_plata_andrar_inte_snittakten_men_48h_namns(self) -> None:
        start = datetime(2026, 11, 10, tzinfo=timezone.utc)
        reset = start + timedelta(days=7)
        rows = [
            _kvot(start + timedelta(days=5, hours=12), "supergrok", 10, reset, "USAGE_PERIOD_TYPE_WEEKLY"),
            _kvot(start + timedelta(days=6), "supergrok", 60, reset, "USAGE_PERIOD_TYPE_WEEKLY"),
        ]
        item = prognoser(rows)[0]
        self.assertAlmostEqual(item.prognos_procent or 0, 70.0, places=4)
        self.assertAlmostEqual(item.prognos_48h or 0, 160.0, places=3)
        self.assertEqual(item.linje_vid_start, 0.0)
        page = render(rows, now=start + timedelta(days=6))
        self.assertIn("70,0 %", page)
        self.assertIn("Senaste 48 timmarna ger 160,0 %", page)

    def test_gamla_punkter_utanfor_fonstren_raknas_inte(self) -> None:
        start = datetime(2026, 11, 1, tzinfo=timezone.utc)
        reset_ny = start + timedelta(days=14)
        rows = [
            _kvot(start, "supergrok", 50, start + timedelta(days=7), "USAGE_PERIOD_TYPE_WEEKLY"),
            _kvot(start + timedelta(days=10), "supergrok", 60, reset_ny, "USAGE_PERIOD_TYPE_WEEKLY"),
            _kvot(start + timedelta(days=12), "supergrok", 90, reset_ny, "USAGE_PERIOD_TYPE_WEEKLY"),
        ]
        item = prognoser(rows)[0]
        self.assertEqual([pct for _, pct in item.punkter], [60.0, 90.0])
        self.assertAlmostEqual(item.prognos_procent or 0, 126.0, places=4)
        self.assertTrue(item.over_taket)
        assert item.nar_taket is not None
        expected = datetime(2026, 11, 13, 13, 20, tzinfo=timezone.utc)
        self.assertAlmostEqual(item.nar_taket.timestamp(), expected.timestamp(), places=3)

    def test_observerad_droppe_startar_om(self) -> None:
        start = datetime(2026, 11, 10, tzinfo=timezone.utc)
        reset = start + timedelta(days=8)
        rows = [
            _kvot(start, "supergrok", 80, reset, "USAGE_PERIOD_TYPE_WEEKLY"),
            _kvot(start + timedelta(days=1), "supergrok", 90, reset, "USAGE_PERIOD_TYPE_WEEKLY"),
            _kvot(start + timedelta(days=2), "supergrok", 10, reset, "USAGE_PERIOD_TYPE_WEEKLY"),
            _kvot(start + timedelta(days=3), "supergrok", 20, reset, "USAGE_PERIOD_TYPE_WEEKLY"),
        ]
        item = prognoser(rows)[0]
        self.assertEqual([pct for _, pct in item.punkter], [10.0, 20.0])
        self.assertAlmostEqual(item.prognos_procent or 0, 70.0, places=4)
        self.assertFalse(item.over_taket)

    def test_for_lite_data(self) -> None:
        start = datetime(2026, 11, 10, tzinfo=timezone.utc)
        reset = start + timedelta(days=6)
        en = [_kvot(start, "supergrok", 10, reset, "USAGE_PERIOD_TYPE_WEEKLY")]
        ensam = prognoser(en)[0]
        self.assertAlmostEqual(ensam.prognos_procent or 0, 70.0, places=4)
        self.assertIsNone(ensam.prognos_48h)
        samma_tid = [
            _kvot(start, "supergrok", 10, reset, "USAGE_PERIOD_TYPE_WEEKLY"),
            _kvot(start, "supergrok", 12, reset, "USAGE_PERIOD_TYPE_WEEKLY"),
        ]
        samma = prognoser(samma_tid)[0]
        self.assertAlmostEqual(samma.prognos_procent or 0, 84.0, places=4)
        self.assertIsNone(samma.prognos_48h)
        utan_reset = [
            _kvot(start, "supergrok", 10, None, "USAGE_PERIOD_TYPE_WEEKLY"),
            _kvot(start + timedelta(days=1), "supergrok", 20, None, "USAGE_PERIOD_TYPE_WEEKLY"),
        ]
        self.assertIsNone(prognoser(utan_reset)[0].prognos_procent)
        page = render(utan_reset, now=start)
        self.assertIn("för lite data", page)
        self.assertIn("SuperGrok", page)
        self.assertNotIn("class='prognoslinje", page)
        self.assertNotIn("över taket", page)
        self.assertNotIn("under taket", page)

    def test_femtimmar_ingar_inte_i_veckoprognosen(self) -> None:
        start = datetime(2026, 11, 10, tzinfo=timezone.utc)
        reset = start + timedelta(hours=5)
        rows = [
            _kvot(start + timedelta(hours=hour), "codex:5h", 10 + hour, reset, "5h")
            for hour in (0, 1, 2)
        ]
        self.assertEqual(prognoser(rows), [])
        page = render(rows, now=start)
        self.assertNotIn("Veckoprognos", page)

    def test_codex_vecka_tas_med(self) -> None:
        start = datetime(2026, 11, 10, tzinfo=timezone.utc)
        reset = start + timedelta(days=4)
        rows = [
            _kvot(start, "codex:vecka", 10, reset, "USAGE_PERIOD_TYPE_WEEKLY"),
            _kvot(start + timedelta(days=1), "codex:vecka", 20, reset, "USAGE_PERIOD_TYPE_WEEKLY"),
        ]
        found = prognoser(rows)
        self.assertEqual(found[0].kalla, "codex:vecka")
        self.assertAlmostEqual(found[0].prognos_procent or 0, 35.0, places=4)
        self.assertFalse(found[0].over_taket)
        page = render(rows, now=start + timedelta(days=1))
        self.assertIn("Codex vecka", page)
        self.assertIn("under taket", page)
        self.assertIn("linje-ok", page)

    def test_sekunder_till_aterstallning_racker(self) -> None:
        start = datetime(2026, 11, 10, tzinfo=timezone.utc)
        rows = [
            _kvot(start, "grok-bot", 10, None, "USAGE_PERIOD_TYPE_WEEKLY", sekunder=6 * 86400),
            _kvot(start + timedelta(days=1), "grok-bot", 20, None, "USAGE_PERIOD_TYPE_WEEKLY", sekunder=5 * 86400),
        ]
        item = prognoser(rows)[0]
        self.assertAlmostEqual(item.prognos_procent or 0, 70.0, places=4)
        self.assertIsNotNone(item.reset_tid)

    def test_grok_bot_snittakt_ligger_mellan_70_och_90(self) -> None:
        reset = datetime(2026, 11, 17, 21, 14, tzinfo=timezone.utc)
        senaste = datetime(2026, 11, 12, 17, 51, tzinfo=timezone.utc)
        rows = [
            _kvot(datetime(2026, 11, 11, 18, 52, tzinfo=timezone.utc), "grok-bot", 7.8, reset, "USAGE_PERIOD_TYPE_WEEKLY"),
            _kvot(senaste, "grok-bot", 19.2, reset, "USAGE_PERIOD_TYPE_WEEKLY"),
        ]
        item = prognoser(rows)[0]
        self.assertEqual(item.kalla, "grok-bot")
        period = (reset - timedelta(days=7))
        vanta = 19.2 * timedelta(days=7).total_seconds() / (senaste - period).total_seconds()
        self.assertAlmostEqual(item.prognos_procent or 0, vanta, places=4)
        self.assertGreaterEqual(item.prognos_procent or 0, 70)
        self.assertLessEqual(item.prognos_procent or 0, 90)
        self.assertFalse(item.over_taket)
        page = render(rows, now=senaste)
        self.assertIn("72,3 %", page)
        self.assertNotIn("Senaste 48 timmarna ger", page)

    def test_stapeldiagram_innehaller_alla_kallor(self) -> None:
        start = datetime(2026, 11, 12, 12, tzinfo=timezone.utc)
        reset = start + timedelta(days=6)
        spec = (
            ("supergrok", 10.0, "USAGE_PERIOD_TYPE_WEEKLY", reset),
            ("grok-bot", 40.0, "USAGE_PERIOD_TYPE_WEEKLY", reset),
            ("supergrok:GrokBuild", 20.0, "USAGE_PERIOD_TYPE_WEEKLY", reset),
            ("supergrok:GrokAppBuilder", 5.0, "USAGE_PERIOD_TYPE_WEEKLY", reset),
            ("supergrok:GrokChat", 8.0, "USAGE_PERIOD_TYPE_WEEKLY", reset),
            ("codex:vecka", 15.0, "USAGE_PERIOD_TYPE_WEEKLY", reset),
            ("codex:5h", 6.0, "5h", start + timedelta(hours=5)),
        )
        rows = [_kvot(start, kalla, pct, rst, period) for kalla, pct, period, rst in spec]
        page = render(rows, now=start)
        start_i = page.index("<svg class='stapel'")
        svg = page[start_i : page.index("</svg>", start_i)]
        self.assertIn("taklinje", svg)
        self.assertIn(">100 %</text>", svg)
        for name in ("SuperGrok", "Grok Bot", "Build", "App Builder", "Chatt", "Codex vecka", "Codex 5 h"):
            self.assertIn(f">{name}</text>", svg)
        self.assertIn("bar-forecast ok", svg)
        self.assertIn("bar-forecast over", svg)
        self.assertIn("bar-pil", svg)
        self.assertEqual(svg.count("bar-forecast"), 6)
        self.assertIn(".bar-nu { fill: var(--accent); }", page)
        self.assertIn(".bar-forecast.ok { fill: var(--ok); stroke: var(--ok); }", page)
        self.assertIn(".bar-forecast.over { fill: var(--over); stroke: var(--over); }", page)
        self.assertIn("fill-opacity: 0.16", page)
        self.assertLess(page.index("stapeldiagram"), page.index("<section class='now'>"))
        self.assertLess(page.index("stapeldiagram"), page.index("Senaste 48 timmarna"))

    def test_codex_gammal_matning_raknas_till_nu(self) -> None:
        """5 % kl. 15:22, periodstart 07:01, nu 21:00, 168 h ger ungefär 60 %."""
        dag = datetime(2026, 11, 13, tzinfo=timezone.utc)
        start = dag.replace(hour=7, minute=1)
        matt = dag.replace(hour=15, minute=22)
        now = dag.replace(hour=21, minute=0)
        reset = start + timedelta(hours=168)
        rows = [_kvot(matt, "codex:vecka", 5, reset, "USAGE_PERIOD_TYPE_WEEKLY")]
        item = prognoser(rows, now)[0]
        elapsed = (now - start).total_seconds()
        vantat = 5.0 * timedelta(hours=168).total_seconds() / elapsed
        self.assertAlmostEqual(vantat, 60.0, delta=1.0)
        self.assertAlmostEqual(item.prognos_procent or 0, vantat, places=4)
        self.assertEqual(item.period_start, start)
        self.assertFalse(item.over_taket)
        page = render(rows, now=now)
        klock = matt.astimezone().strftime("%H:%M")
        self.assertIn(f"senast mätt kl. {klock}", page)
        self.assertIn(f"{vantat:.1f}".replace(".", ",") + " %", page)

        reset_5 = start + timedelta(hours=5)
        matt_5 = dag.replace(hour=8, minute=1)
        now_5 = dag.replace(hour=10, minute=1)
        rows_5 = [_kvot(matt_5, "codex:5h", 10, reset_5, "5h")]
        item_5 = femtimmarsprognoser(rows_5, now_5)[0]
        elapsed_5 = (now_5 - start).total_seconds()
        vantat_5 = 10.0 * timedelta(hours=5).total_seconds() / elapsed_5
        self.assertAlmostEqual(item_5.prognos_procent or 0, vantat_5, places=4)
        page_5 = render(rows_5, now=now_5)
        self.assertIn(f"senast mätt kl. {matt_5.astimezone().strftime('%H:%M')}", page_5)
        self.assertNotIn("Veckoprognos", page_5)

        grok = [_kvot(matt, "supergrok", 5, reset, "USAGE_PERIOD_TYPE_WEEKLY")]
        gammal = 5.0 * timedelta(hours=168).total_seconds() / (matt - start).total_seconds()
        self.assertGreater(gammal, 100)
        self.assertAlmostEqual(prognoser(grok, now)[0].prognos_procent or 0, gammal, places=4)



class AllaDelposterTest(unittest.TestCase):
    def test_totalen_tas_fran_api_och_alla_delposter_kommer_med(self) -> None:
        snap = parse_billing(
            {
                "config": {
                    "creditUsagePercent": 10.0,
                    "currentPeriod": {"type": "USAGE_PERIOD_TYPE_WEEKLY", "end": "2026-11-17T07:25:36Z"},
                    "productUsage": [
                        {"product": "GrokImagine", "usagePercent": 5.0},
                        {"product": "GrokBuild", "usagePercent": 4.0},
                        {"product": "GrokAppBuilder", "usagePercent": 1.0},
                        {"product": "GrokChat"},
                        {"product": "GrokNyTjanst", "usagePercent": 0.5},
                    ],
                }
            }
        )
        self.assertEqual(snap.used_percent, 10.0)
        self.assertEqual(
            [item.product for item in snap.products],
            ["GrokImagine", "GrokBuild", "GrokAppBuilder", "GrokNyTjanst", "GrokChat"],
        )

    def test_summa_av_alla_delposter_om_totalen_saknas(self) -> None:
        snap = parse_billing(
            {
                "config": {
                    "currentPeriod": {"type": "USAGE_PERIOD_TYPE_WEEKLY", "end": "2026-11-17T07:25:36Z"},
                    "productUsage": [
                        {"product": "GrokBuild", "usagePercent": 4},
                        {"product": "GrokImagine", "usagePercent": 3},
                        {"product": "GrokAppBuilder", "usagePercent": 1},
                    ],
                }
            }
        )
        self.assertEqual(snap.used_percent, 8.0)

    def test_namn_for_kanda_och_okanda_nycklar(self) -> None:
        from ai_matare.labels import source_label

        self.assertEqual(source_label("supergrok:GrokImagine"), "Imagine")
        self.assertEqual(source_label("supergrok:GrokAppBuilder"), "App Builder")
        self.assertEqual(source_label("supergrok:GrokNyTjanst"), "Ny Tjanst")
        self.assertEqual(source_label("supergrok:video_studio"), "video studio")

    def test_rapport_visar_alla_delar_och_summan(self) -> None:
        now = datetime(2026, 11, 14, 14, 0, tzinfo=timezone.utc)
        reset = datetime(2026, 11, 17, 7, 25, tzinfo=timezone.utc)
        week = "USAGE_PERIOD_TYPE_WEEKLY"
        gammal = now - timedelta(hours=1)
        rows = [
            _kvot(gammal, "supergrok", 5, reset, week),
            _kvot(gammal, "supergrok:GrokGammal", 5, reset, week),
            _kvot(now, "supergrok", 10, reset, week),
            _kvot(now, "supergrok:GrokImagine", 5, reset, week),
            _kvot(now, "supergrok:GrokBuild", 4, reset, week),
            _kvot(now, "supergrok:GrokAppBuilder", 1, reset, week),
            _kvot(now, "supergrok:GrokNyTjanst", 0, reset, week),
        ]
        page = render(rows, now=now)
        self.assertIn("Delar: ", page)
        self.assertIn("Imagine 5,0 %", page)
        self.assertIn("Ny Tjanst 0,0 %", page)
        self.assertIn("= 10,0 %", page)
        start_i = page.index("<svg class='stapel'")
        svg = page[start_i : page.index("</svg>", start_i)]
        for name in ("SuperGrok", "Imagine", "Build", "App Builder", "Ny Tjanst"):
            self.assertIn(f">{name}</text>", svg)
        # En delpost som inte kom med i senaste svaret visas inte längre.
        self.assertNotIn("Gammal", svg)
        self.assertNotIn("Gammal", page.split("<section class='now'>", 1)[1].split("</section>", 1)[0])


class UtgangetFonsterTest(unittest.TestCase):
    def test_codex_5h_efter_aterstallning_ar_okant(self) -> None:
        matt = datetime(2026, 11, 12, 14, 22, tzinfo=timezone.utc)
        now = datetime(2026, 11, 14, 14, 0, tzinfo=timezone.utc)
        rows = [
            _kvot(matt, "codex:5h", 6, matt + timedelta(hours=4), "5h"),
            _kvot(matt, "codex:vecka", 5, datetime(2026, 11, 19, 6, 1, tzinfo=timezone.utc), "USAGE_PERIOD_TYPE_WEEKLY"),
        ]
        page = render(rows, now=now)
        self.assertIn("Ingen mätning i aktuellt fönster", page)
        self.assertNotIn("94,0 % kvar", page)
        self.assertNotIn("återställning om nu", page)
        self.assertIn("95,0 % kvar", page)
        self.assertIn("Endast Codex CLI, kan underskatta", page)
        item_5 = femtimmarsprognoser(rows, now)[0]
        self.assertTrue(item_5.utgangen)
        self.assertIsNone(item_5.prognos_procent)
        vecka = prognoser(rows, now)[0]
        self.assertFalse(vecka.utgangen)
        self.assertIsNotNone(vecka.prognos_procent)
        start_i = page.index("<svg class='stapel'")
        svg = page[start_i : page.index("</svg>", start_i)]
        self.assertIn(">okänt</text>", svg)


class TidKvarTest(unittest.TestCase):
    def test_gransfall(self) -> None:
        self.assertEqual(format_tid_kvar(0), "–")
        self.assertEqual(format_tid_kvar(59 * 60), "59m")
        self.assertEqual(format_tid_kvar(23 * 3600 + 59 * 60), "23h 59m")
        self.assertEqual(format_tid_kvar(24 * 3600), "1d 0h")
        self.assertEqual(format_tid_kvar(None), "–")

    def test_exempel_och_enhetsgranser(self) -> None:
        self.assertEqual(format_tid_kvar(38 * 60), "38m")
        self.assertEqual(format_tid_kvar(59 * 60 + 59), "59m")
        self.assertEqual(format_tid_kvar(60 * 60), "1h 0m")
        self.assertEqual(format_tid_kvar(5 * 3600 + 20 * 60), "5h 20m")
        self.assertEqual(format_tid_kvar(24 * 3600 - 1), "23h 59m")
        self.assertEqual(format_tid_kvar(86400 + 4 * 3600), "1d 4h")
        self.assertEqual(format_tid_kvar(86400 + 4 * 3600 + 20 * 60), "1d 4h")
        self.assertEqual(format_tid_kvar(-30), "–")

    def test_stapel_visar_tid_kvar(self) -> None:
        now = datetime(2026, 11, 14, 12, tzinfo=timezone.utc)
        matt = now - timedelta(hours=3)
        reset = now + timedelta(days=1, hours=4)
        week = "USAGE_PERIOD_TYPE_WEEKLY"
        rows = [
            _kvot(matt, "supergrok", 95, reset, week),
            _kvot(matt, "supergrok:GrokBuild", 10, None, week),
            _kvot(matt, "supergrok:GrokChat", 95, reset, week),
            _kvot(matt, "supergrok:GrokImagine", 3, now + timedelta(minutes=38), week),
            _kvot(now, "grok-bot", 10, None, week),
            _kvot(now - timedelta(hours=2), "codex:vecka", 10, now + timedelta(hours=5, minutes=20), week),
            _kvot(now - timedelta(hours=6), "codex:5h", 6, now - timedelta(hours=1), "5h"),
        ]
        page = render(rows, now=now)
        start_i = page.index("<svg class='stapel'")
        svg = page[start_i : page.index("</svg>", start_i)]
        over = re.findall(r"class='bar-kvar over'[^>]*>([^<]*)</text>", svg)
        gray = re.findall(r"class='bar-kvar' [^>]*>([^<]*)</text>", svg)
        self.assertEqual(over, ["1d 4h", "1d 4h"])
        self.assertEqual(gray.count("1d 4h"), 1)
        self.assertIn("38m", gray)
        self.assertIn("5h 20m", gray)
        self.assertNotIn("7h 20m", svg)
        self.assertNotIn("1d 7h", svg)
        self.assertEqual(gray.count("–"), 2)
        self.assertIn(".bar-kvar { fill: var(--muted);", page)
        self.assertIn(".bar-kvar.over { fill: var(--over);", page)
        varde_y = [float(y) for y in re.findall(r"class='bar-varde' x='[^']*' y='([0-9.]+)'", svg)]
        kvar_y = [float(y) for y in re.findall(r"class='bar-kvar(?: over)?' x='[^']*' y='([0-9.]+)'", svg)]
        self.assertTrue(kvar_y)
        self.assertGreater(min(kvar_y), max(varde_y))


class TidsgransTest(unittest.TestCase):
    def test_nyckelring_som_hanger_ger_fel_inte_hang(self) -> None:
        import ai_matare.bot_auth as bot_auth

        original = bot_auth.subprocess.run

        def hanger(*args, **kwargs):  # noqa: ANN001
            self.assertIn("timeout", kwargs)
            raise subprocess.TimeoutExpired(cmd="security", timeout=kwargs["timeout"])

        bot_auth.subprocess.run = hanger
        try:
            with self.assertRaises(bot_auth.BotAuthError) as ctx:
                bot_auth._security_read("tjanst", "konto")
        finally:
            bot_auth.subprocess.run = original
        self.assertIn("tidsgräns", str(ctx.exception))

    def test_samla_haller_inte_las_under_natanrop(self) -> None:
        import ai_matare.collect as collect

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "matare.sqlite"
            connect(db_path).close()
            sag: list[bool] = []

            def grok(conn, now, *, auth_path=None):  # noqa: ANN001
                other = connect(db_path)
                try:
                    other.execute("BEGIN IMMEDIATE")
                    other.rollback()
                    sag.append(True)
                finally:
                    other.close()
                insert_row(conn, tid=now, kalla="supergrok", procent_anvant=10.0,
                           aterstallning_tid=None, plan=None, periodtyp=None, ok=True, fel=None)
                return ["SuperGrok: 10.0 % använt"]

            orig_grok, orig_bot = collect.collect_grok, collect.collect_bot
            collect.collect_grok = grok
            collect.collect_bot = lambda conn, now: []
            try:
                collect.samla(db_path=db_path, html_path=Path(tmp) / "r.html", sessions_dir=Path(tmp) / "saknas")
            finally:
                collect.collect_grok, collect.collect_bot = orig_grok, orig_bot
            self.assertEqual(sag, [True])
            conn = connect(db_path)
            try:
                self.assertEqual([row.kalla for row in load_rows(conn)], ["supergrok"])
            finally:
                conn.close()


def _stapel_svg(page: str) -> str:
    start_i = page.index("<svg class='stapel'")
    return page[start_i : page.index("</svg>", start_i)]


def _stapel_kolumner(svg: str) -> dict[str, dict[str, list]]:
    """En post per kvotnamn, med texter och stapelrectanglar i den kolumnen."""
    texter = re.findall(
        r"<text class='([^']*)' x='([0-9.]+)' y='[0-9.]+' text-anchor='middle'(?: style='font-size:[0-9.]+px')?>([^<]*)</text>",
        svg,
    )
    staplar = []
    for klass, x, bredd, hojd in re.findall(
        r"<rect class='([^']+)' x='([0-9.]+)' y='[0-9.]+' width='([0-9.]+)' height='([0-9.]+)'",
        svg,
    ):
        if klass == "chart-bg":
            continue
        staplar.append((klass, float(x) + float(bredd) / 2.0, float(hojd)))
    grupper: dict[str, list[tuple[str, str]]] = {}
    for klass, x, text in texter:
        grupper.setdefault(x, []).append((klass, text))
    resultat: dict[str, dict[str, list]] = {}
    for x, items in grupper.items():
        namn = next((text for klass, text in items if klass == "axis"), x)
        mitt = float(x)
        resultat[namn] = {
            "texter": items,
            "staplar": [bar for bar in staplar if abs(bar[1] - mitt) < 0.6],
            "x": mitt,
        }
    return resultat


class NollKvotTest(unittest.TestCase):
    def test_matt_noll_ger_ingen_stapel_men_ny_kvot(self) -> None:
        now = datetime(2026, 11, 14, 12, tzinfo=timezone.utc)
        reset = now + timedelta(days=5)
        week = "USAGE_PERIOD_TYPE_WEEKLY"
        kallor = (
            "supergrok",
            "supergrok:GrokBuild",
            "supergrok:GrokImagine",
            "supergrok:GrokAppBuilder",
            "supergrok:GrokNyTjanst",
            "grok-bot",
            "codex:vecka",
            "codex:5h",
        )
        rows = []
        for source in kallor:
            if source == "codex:5h":
                ater, period = now + timedelta(hours=4), "5h"
            elif source == "supergrok:GrokBuild":
                ater, period = None, week
            else:
                ater, period = reset, week
            rows.append(_kvot(now, source, 0, ater, period))
        page = render(rows, now=now)
        svg = _stapel_svg(page)
        self.assertNotIn("<rect class='bar-", svg)
        self.assertNotIn("bar-grund", page)
        self.assertNotIn("grundlinje", page)
        self.assertIn("viewBox='0 0 760 ", svg)
        kolumner = _stapel_kolumner(svg)
        for source in kallor:
            namn = source_label(source)
            self.assertIn(namn, kolumner, namn)
            texter = kolumner[namn]["texter"]
            self.assertIn(("bar-varde", "0,0 %"), texter)
            self.assertIn(("bar-ny", "ny kvot"), texter)
            self.assertFalse(kolumner[namn]["staplar"], namn)
        ordning = (
            "SuperGrok",
            "App Builder",
            "Build",
            "Imagine",
            "Ny Tjanst",
            "Grok Bot",
            "Codex vecka",
            "Codex 5 h",
        )
        xs = [kolumner[namn]["x"] for namn in ordning]
        self.assertEqual(xs, sorted(xs))
        self.assertEqual(len(set(round(x, 1) for x in xs)), len(ordning))
        super_tid = next(text for klass, text in kolumner["SuperGrok"]["texter"] if klass.startswith("bar-kvar"))
        build_tid = next(text for klass, text in kolumner["Build"]["texter"] if klass.startswith("bar-kvar"))
        self.assertEqual(super_tid, "5d 0h")
        self.assertEqual(build_tid, super_tid)
        nu = page.split("<section class='now'>", 1)[1].split("</section>", 1)[0]
        self.assertEqual(nu.count(">ny kvot</p>"), len(kallor))

    def test_okant_ger_okant_utan_stapel(self) -> None:
        matt = datetime(2026, 11, 12, 14, tzinfo=timezone.utc)
        now = datetime(2026, 11, 14, 14, tzinfo=timezone.utc)
        rows = [
            _kvot(matt, "codex:5h", 6, matt + timedelta(hours=4), "5h"),
            Row(now, "grok-bot", None, None, None, None, None, False, "kunde inte läsa"),
            _kvot(now, "supergrok", 0, now + timedelta(days=4), "USAGE_PERIOD_TYPE_WEEKLY"),
        ]
        page = render(rows, now=now)
        kolumner = _stapel_kolumner(_stapel_svg(page))
        for namn in ("Codex 5 h", "Grok Bot"):
            texter = kolumner[namn]["texter"]
            self.assertIn(("bar-okant", "okänt"), texter)
            self.assertFalse(kolumner[namn]["staplar"], namn)
            self.assertNotIn("ny kvot", " ".join(text for _, text in texter))
        self.assertFalse(kolumner["SuperGrok"]["staplar"])
        self.assertIn(("bar-varde", "0,0 %"), kolumner["SuperGrok"]["texter"])
        self.assertIn(("bar-ny", "ny kvot"), kolumner["SuperGrok"]["texter"])
        self.assertIn(".bar-okant { fill: var(--muted);", page)
        self.assertNotIn("94,0 % kvar", page)
        nu = page.split("<section class='now'>", 1)[1].split("</section>", 1)[0]
        artiklar = re.findall(r"<article class='meter[^']*'>(.*?)</article>", nu)
        okanda = [artikel for artikel in artiklar if ">okänt</p>" in artikel]
        self.assertEqual(len(okanda), 2)
        for artikel in okanda:
            self.assertNotIn("class='bar'", artikel)
            self.assertNotIn("grundlinje", artikel)
            self.assertNotIn("ny kvot", artikel)
        self.assertIn("kunde inte läsa", nu)
        self.assertIn("Ingen mätning i aktuellt fönster", nu)
        self.assertIn("100,0 % kvar", nu)

    def test_tillfalligt_fel_behaller_senaste_bra_siffra(self) -> None:
        bra = datetime(2026, 11, 29, 19, 18, tzinfo=timezone.utc)
        fel = datetime(2026, 11, 29, 19, 33, tzinfo=timezone.utc)
        now = fel
        reset = datetime(2026, 12, 1, 21, 14, tzinfo=timezone.utc)
        week = "USAGE_PERIOD_TYPE_WEEKLY"
        rows = [
            _kvot(bra, "grok-bot", 53.1, reset, week),
            Row(fel, "grok-bot", None, None, None, None, None, False, "tidsgräns"),
            _kvot(fel, "supergrok", 15.0, fel + timedelta(days=1, hours=11), week),
            _kvot(fel, "supergrok:GrokBuild", 14.0, fel + timedelta(days=1, hours=11), week),
        ]
        page = render(rows, now=now)
        kolumner = _stapel_kolumner(_stapel_svg(page))
        grok = kolumner["Grok Bot"]
        self.assertIn(("bar-varde", "53,1 %"), grok["texter"])
        self.assertNotIn(("bar-okant", "okänt"), grok["texter"])
        self.assertIn(("bar-alder", "för 15 min"), grok["texter"])
        self.assertTrue(any(klass == "bar-nu" for klass, _x, _h in grok["staplar"]))
        nu = page.split("<section class='now'>", 1)[1].split("</section>", 1)[0]
        self.assertIn("53,1 %", nu)
        self.assertIn("tidsgräns", nu)
        self.assertIn("Visar senaste giltiga siffra", nu)
        self.assertIn("Dataålder 15 min", nu)
        artikel = nu.split("Grok Bot", 1)[1].split("</article>", 1)[0]
        self.assertNotIn(">okänt</p>", artikel)

    def test_utgånget_fonster_ersätts_inte_av_gammal_siffra(self) -> None:
        bra = datetime(2026, 11, 28, 18, 54, tzinfo=timezone.utc)
        reset = datetime(2026, 11, 28, 23, 45, tzinfo=timezone.utc)
        fel = datetime(2026, 11, 29, 19, 33, tzinfo=timezone.utc)
        now = fel
        rows = [
            _kvot(bra, "codex:5h", 2.0, reset, "5h"),
            Row(fel, "codex:5h", None, None, None, None, None, False, "tidsgräns"),
        ]
        page = render(rows, now=now)
        kolumner = _stapel_kolumner(_stapel_svg(page))
        texter = kolumner["Codex 5 h"]["texter"]
        self.assertIn(("bar-okant", "okänt"), texter)
        self.assertFalse(kolumner["Codex 5 h"]["staplar"])
        self.assertFalse(any(klass == "bar-alder" for klass, _text in texter))

    def test_noll_delkvot_finns_kvar_i_rapporten(self) -> None:
        snap = parse_billing(
            {
                "config": {
                    "creditUsagePercent": 3.0,
                    "currentPeriod": {"type": "USAGE_PERIOD_TYPE_WEEKLY", "end": "2026-11-17T12:00:00Z"},
                    "productUsage": [
                        {"product": "GrokImagine", "usagePercent": 3},
                        {"product": "GrokBuild", "usagePercent": 0},
                        {"product": "GrokChat", "usagePercent": 0.0},
                    ],
                }
            }
        )
        self.assertEqual(snap.used_percent, 3.0)
        nollor = [item.product for item in snap.products if item.usage_percent == 0]
        self.assertEqual(nollor, ["GrokBuild", "GrokChat"])
        now = datetime(2026, 11, 14, 12, tzinfo=timezone.utc)
        reset = now + timedelta(days=3)
        week = "USAGE_PERIOD_TYPE_WEEKLY"
        rows = [_kvot(now, "supergrok", snap.used_percent, reset, week)]
        rows.extend(
            _kvot(now, f"supergrok:{product.product}", product.usage_percent, reset, week)
            for product in snap.products
        )
        rows.append(_kvot(now - timedelta(hours=2), "supergrok:GrokGammal", 0, reset, week))
        page = render(rows, now=now)
        kolumner = _stapel_kolumner(_stapel_svg(page))
        self.assertIn("Build", kolumner)
        self.assertIn("Chatt", kolumner)
        self.assertIn("Imagine", kolumner)
        self.assertNotIn("Gammal", kolumner)
        self.assertIn(("bar-ny", "ny kvot"), kolumner["Build"]["texter"])
        self.assertIn(("bar-ny", "ny kvot"), kolumner["Chatt"]["texter"])
        self.assertFalse(kolumner["Build"]["staplar"])
        self.assertFalse(kolumner["Chatt"]["staplar"])
        self.assertTrue(kolumner["Imagine"]["staplar"])
        self.assertNotIn("bar-grund", page)
        xs = [kolumner[namn]["x"] for namn in ("SuperGrok", "Build", "Chatt", "Imagine")]
        self.assertEqual(xs, sorted(xs))
        self.assertIn("Build 0,0 %", page)
        self.assertIn("Chatt 0,0 %", page)
        self.assertIn("<td>Build</td>", page)
        self.assertIn("<td>Chatt</td>", page)
        nu = page.split("<section class='now'>", 1)[1].split("</section>", 1)[0]
        artiklar = re.findall(r"<article class='meter[^']*'>(.*?)</article>", nu)
        build = next(artikel for artikel in artiklar if ">Build</h3>" in artikel)
        chatt = next(artikel for artikel in artiklar if ">Chatt</h3>" in artikel)
        imagine = next(artikel for artikel in artiklar if ">Imagine</h3>" in artikel)
        self.assertIn("ny kvot", build)
        self.assertNotIn("grundlinje", build)
        self.assertIn("ny kvot", chatt)
        self.assertNotIn("ny kvot", imagine)
        self.assertNotIn("Gammal", nu)

    def test_manga_delkvoter_far_egen_kolumn_utan_krock(self) -> None:
        now = datetime(2026, 11, 14, 12, tzinfo=timezone.utc)
        reset = now + timedelta(days=4)
        week = "USAGE_PERIOD_TYPE_WEEKLY"
        kallor = ["supergrok", "grok-bot", "codex:vecka", "codex:5h"]
        delkvoter = [f"supergrok:GrokProdukt{i:02d}LangtNamn" for i in range(14)]
        delkvoter.append("supergrok:video_studio")
        kallor[1:1] = delkvoter
        rows = []
        for source in kallor:
            procent = 0 if source in ("supergrok:GrokProdukt00LangtNamn", "supergrok:video_studio") else 12
            if source == "codex:5h":
                ater, period = now + timedelta(hours=3), "5h"
            else:
                ater, period = reset, week
            rows.append(_kvot(now, source, procent, ater, period))
        page = render(rows, now=now)
        svg = _stapel_svg(page)
        self.assertIn("max-width:none", svg)
        self.assertGreater(int(re.search(r"viewBox='0 0 (\d+)", svg).group(1)), 760)
        namn = re.findall(
            r"<text class='axis' x='([0-9.]+)' y='[0-9.]+' text-anchor='middle' style='font-size:([0-9.]+)px'>([^<]*)</text>",
            svg,
        )
        namn.sort(key=lambda item: float(item[0]))
        self.assertEqual(namn[0][2], "SuperGrok")
        self.assertEqual([item[2] for item in namn[-3:]], ["Grok Bot", "Codex vecka", "Codex 5 h"])
        font = float(namn[0][1])
        for fore, efter in zip(namn, namn[1:]):
            avstand = float(efter[0]) - float(fore[0])
            behov = (len(fore[2]) + len(efter[2])) / 2 * font * 0.5
            self.assertGreaterEqual(avstand, behov, f"{fore[2]} / {efter[2]}")
        kolumner = _stapel_kolumner(svg)
        noll = source_label("supergrok:GrokProdukt00LangtNamn")
        okand = source_label("supergrok:video_studio")
        self.assertEqual(okand, "video studio")
        for namn_noll in (noll, okand):
            self.assertIn(namn_noll, kolumner)
            self.assertFalse(kolumner[namn_noll]["staplar"], namn_noll)
            self.assertIn(("bar-ny", "ny kvot"), kolumner[namn_noll]["texter"])
            self.assertIn(("bar-varde", "0,0 %"), kolumner[namn_noll]["texter"])
        self.assertLess(kolumner["SuperGrok"]["x"], kolumner[noll]["x"])
        self.assertLess(kolumner[okand]["x"], kolumner["Grok Bot"]["x"])


if __name__ == "__main__":
    unittest.main()


class KandaDelkvoterEfterResetTest(unittest.TestCase):
    def test_kand_delkvot_saknas_visas_som_ny_kvot(self):
        from datetime import datetime, timedelta, timezone
        from ai_matare.db import Row
        from ai_matare import report
        now = datetime(2026, 11, 17, 14, 0, tzinfo=timezone.utc)
        reset = now + timedelta(days=6)
        def r(t, kalla, pct):
            return Row(t, kalla, pct, reset, None, None, "vecka", True, None)
        old = now - timedelta(days=1)
        rows = [r(old, "supergrok", 8.0), r(old, "supergrok:imagine", 3.0), r(old, "supergrok:build", 5.0),
                r(now, "supergrok", 0.0)]
        html = report._stapel(rows, now)
        self.assertIn(report.source_label("supergrok:imagine"), html)
        self.assertIn(report.source_label("supergrok:build"), html)
        self.assertGreaterEqual(html.count("ny kvot"), 3)
