"""Automated unit, schema, CLI, recipe, and privacy-hygiene tests for ats-hiring-signals-cookbook."""

from __future__ import annotations

import csv
import io
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ats_signals_cookbook import (
    ACTOR_ID,
    STANDBY_BASE_URL,
    STANDBY_MCP_URL,
    AtsHiringIntentClient,
    rank_outbound_accounts,
    signals_to_csv,
)
from ats_signals_cookbook.cli import main as cli_main


SAMPLE_SIGNALS = {
    "boardsChecked": 2,
    "boardsSucceeded": 2,
    "signals": [
        {
            "companyName": "Vercel",
            "companySlug": "vercel",
            "ats": "greenhouse",
            "boardUrl": "https://job-boards.greenhouse.io/vercel",
            "totalOpenRoles": 81,
            "postedLast7Days": 12,
            "postedLast30Days": 39,
            "hiringVelocityScore": 84,
            "hiringSurge": True,
            "isHiringAI": True,
            "aiRolesCount": 9,
            "aiRolesPct": 11,
            "isScalingEnterpriseSales": True,
            "enterpriseSalesRolesCount": 14,
            "isHiringSecurityCompliance": True,
            "securityRolesCount": 4,
            "isHiringDataInfra": True,
            "dataInfraRolesCount": 5,
            "isHiringExecutiveLeadership": False,
            "executiveRolesCount": 0,
            "remoteRatioPct": 62,
            "medianSalaryUsd": 215000,
            "topTechStack": [{"tech": "Next.js", "count": 21}, {"tech": "TypeScript", "count": 18}],
            "buyingIntentSummary": "Vercel buying-intent signals: Hiring AI/ML (9 roles, 11%), Scaling Enterprise Sales/GTM (14 roles).",
        },
        {
            "companyName": "Outreach",
            "companySlug": "outreach",
            "ats": "lever",
            "boardUrl": "https://jobs.lever.co/outreach",
            "totalOpenRoles": 14,
            "postedLast7Days": 1,
            "postedLast30Days": 5,
            "hiringVelocityScore": 33,
            "hiringSurge": False,
            "isHiringAI": False,
            "aiRolesCount": 0,
            "aiRolesPct": 0,
            "isScalingEnterpriseSales": True,
            "enterpriseSalesRolesCount": 4,
            "isHiringSecurityCompliance": False,
            "securityRolesCount": 0,
            "isHiringDataInfra": False,
            "dataInfraRolesCount": 0,
            "isHiringExecutiveLeadership": False,
            "executiveRolesCount": 0,
            "remoteRatioPct": 40,
            "medianSalaryUsd": 165000,
            "topTechStack": [{"tech": "Python", "count": 4}],
            "buyingIntentSummary": "Outreach buying-intent signals: Scaling Enterprise Sales/GTM (4 roles).",
        },
    ],
    "failedBoards": [],
}


class ClientUnitTests(unittest.TestCase):
    def test_requires_token(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ValueError):
                AtsHiringIntentClient()

    def test_rest_endpoints_build_expected_urls(self) -> None:
        client = AtsHiringIntentClient(apify_token="test_token_123")
        seen = []

        def fake_req(method, url, **kwargs):
            seen.append((method, url, kwargs))
            return {"ok": True}

        with patch.object(client, "_request_json", side_effect=fake_req):
            client.detect_ats(["stripe.com", "linear"])
            client.get_hiring_signals(companies=["greenhouse:vercel", "ashby:linear"])
            client.search_jobs(preset="ai_leaders", keyword="ML", remote_only=True, posted_within_days=7, limit=15)
            client.run_batch_sync({"companies": ["greenhouse:vercel"]}, max_total_charge_usd=0.25)

        self.assertIn(f"{STANDBY_BASE_URL}/api/detect-ats?query=stripe.com%2Clinear", seen[0][1])
        self.assertIn(f"{STANDBY_BASE_URL}/api/signals?companies=greenhouse%3Avercel%2Cashby%3Alinear", seen[1][1])
        self.assertIn("preset=ai_leaders", seen[2][1])
        self.assertIn("remoteOnly=true", seen[2][1])
        self.assertIn("postedWithinDays=7", seen[2][1])
        # Verify Apify v2 tilde '~' syntax (never '/')
        self.assertIn(f"/acts/{ACTOR_ID}/run-sync-get-dataset-items?", seen[3][1])
        self.assertIn("maxTotalChargeUsd=0.2500", seen[3][1])

    def test_mcp_tool_call_parses_json_text(self) -> None:
        client = AtsHiringIntentClient(apify_token="test_token_123")
        mock_rpc = {
            "jsonrpc": "2.0",
            "id": 1,
            "result": {"content": [{"type": "text", "text": json.dumps({"matches": [{"query": "linear", "ats": "ashby"}]})}]},
        }
        with patch.object(client, "_request_json", return_value=mock_rpc) as mocked:
            parsed = client.mcp_call_tool("detect_company_ats", {"queries": ["linear"]})

        self.assertEqual(parsed["matches"][0]["ats"], "ashby")
        args, kwargs = mocked.call_args
        self.assertEqual(args[0], "POST")
        self.assertEqual(args[1], STANDBY_MCP_URL)
        self.assertEqual(kwargs["payload"]["method"], "tools/call")

    def test_rank_outbound_accounts_and_csv_export(self) -> None:
        ranked = rank_outbound_accounts(
            SAMPLE_SIGNALS["signals"],
            require_surge=True,
            required_flags=["isHiringAI", "isScalingEnterpriseSales"],
        )
        self.assertEqual(len(ranked), 1)
        self.assertEqual(ranked[0]["companyName"], "Vercel")
        self.assertGreaterEqual(ranked[0]["outboundPriorityScore"], 84)

        csv_text = signals_to_csv(ranked)
        rows = list(csv.DictReader(io.StringIO(csv_text)))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["companySlug"], "vercel")
        self.assertEqual(rows[0]["ats"], "greenhouse")
        self.assertIn("Next.js (21)", rows[0]["topTechStack"])

    def test_cli_signals_csv_output(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_csv = Path(td) / "accounts.csv"
            with patch.object(AtsHiringIntentClient, "get_hiring_signals", return_value=SAMPLE_SIGNALS):
                rc = cli_main(
                    [
                        "--token",
                        "test_token_123",
                        "signals",
                        "--companies",
                        "greenhouse:vercel",
                        "lever:outreach",
                        "--format",
                        "csv",
                        "--out",
                        str(out_csv),
                    ]
                )
            self.assertEqual(rc, 0)
            content = out_csv.read_text(encoding="utf-8")
            self.assertIn("Vercel", content)
            self.assertIn("Outreach", content)


class RecipeAndHygieneTests(unittest.TestCase):
    def test_all_json_recipes_valid_and_use_placeholders(self) -> None:
        json_files = sorted((ROOT / "recipes").rglob("*.json"))
        self.assertGreaterEqual(len(json_files), 6)
        for jf in json_files:
            data = json.loads(jf.read_text(encoding="utf-8"))
            self.assertIsInstance(data, dict, f"{jf} must parse as a JSON object")

        # Validate n8n workflow export conventions
        n8n = json.loads((ROOT / "recipes/n8n/ats-hiring-surge-alert-workflow.json").read_text(encoding="utf-8"))
        self.assertFalse(n8n["active"], "Example n8n workflow must be inactive by default")
        self.assertGreaterEqual(len(n8n["nodes"]), 6)
        self.assertIn("Fetch 6-ATS Buying-Intent Signals", n8n["connections"])

    def test_python_recipes_compile_cleanly(self) -> None:
        py_files = sorted((ROOT / "recipes").rglob("*.py"))
        self.assertGreaterEqual(len(py_files), 3)
        for pf in py_files:
            src = pf.read_text(encoding="utf-8")
            compile(src, str(pf), "exec")

    def test_zero_secrets_pii_or_unreleased_actors(self) -> None:
        forbidden = [
            (r"apify_api_[A-Za-z0-9]{10,}", "Hardcoded Apify token"),
            (r"ghp_[A-Za-z0-9]{20,}", "Hardcoded GitHub PAT"),
            (r"cuhuuhoang|hoangch|itim\.vn|coccoc", "Personal or employer identifier"),
            (r"polymarket-kalshi-odds-mcp", "Unreleased private actor reference"),
        ]
        for path in sorted(ROOT.rglob("*")):
            if not path.is_file() or ".git" in path.parts or "__pycache__" in path.parts or path.name == "test_cookbook.py":
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for pattern, label in forbidden:
                self.assertIsNone(
                    re.search(pattern, text, re.I),
                    f"Hygiene failure ({label}) in {path.relative_to(ROOT)}",
                )


if __name__ == "__main__":
    unittest.main()
