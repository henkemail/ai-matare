"""Enhetstester utan nätverk och utan riktiga token."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ai_matare.aggregate import buckets  # noqa: E402
from ai_matare.bot_auth import decrypt_safe_storage  # noqa: E402
from ai_matare.bot_usage import parse_usage  # noqa: E402
from ai_matare.collect import demo  # noqa: E402
from ai_matare.db import Row, connect, load_rows  # noqa: E402
from ai_matare.grok_auth import load_credential  # noqa: E402
from ai_matare.grok_usage import parse_billing  # noqa: E402
from ai_matare.redact import redact  # noqa: E402
from ai_matare.report import render  # noqa: E402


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


if __name__ == "__main__":
    unittest.main()
