"""Automated unit, offline analyzer, baseline diff, SARIF 2.1.0, CLI, Action, recipe, and hygiene tests."""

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

import ats_hiring_signals
from ats_signals_cookbook import (
    ACTOR_ID,
    APIFY_ACTOR_URL,
    STANDBY_BASE_URL,
    STANDBY_MCP_URL,
    AtsApiError,
    AtsHiringIntentClient,
    __version__,
    analyze_snapshot,
    get_demo_jobs,
    rank_outbound_accounts,
    signals_to_csv,
    to_sarif,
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
    def test_shim_package_exports_and_version(self) -> None:
        self.assertEqual(__version__, "0.1.0")
        self.assertEqual(ats_hiring_signals.__version__, "0.1.0")
        self.assertIs(ats_hiring_signals.AtsHiringIntentClient, AtsHiringIntentClient)
        self.assertEqual(ACTOR_ID, "everlasting_card~ats-hiring-intent-mcp")
        self.assertEqual(APIFY_ACTOR_URL, "https://apify.com/everlasting_card/ats-hiring-intent-mcp")

    def test_requires_token_with_free_tier_hint(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ValueError) as ctx:
                AtsHiringIntentClient()
            self.assertIn("$5/mo", str(ctx.exception))
            self.assertIn(APIFY_ACTOR_URL, str(ctx.exception))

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

    def test_legacy_cli_signals_csv_output(self) -> None:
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


class AnalyzerAndMonitorCliTests(unittest.TestCase):
    def test_demo_mode_triggers_all_four_rules_and_valid_sarif(self) -> None:
        report = analyze_snapshot(get_demo_jobs(), mode="demo", keywords=["PyTorch", "MCP"])
        summary = report["summary"]
        self.assertEqual(summary["companiesAnalyzed"], 4)
        self.assertEqual(summary["totalJobs"], 12)
        self.assertGreaterEqual(summary["signalCount"], 4)

        rule_ids = {f["ruleId"] for f in report["findings"]}
        self.assertEqual(rule_ids, {"ATS001", "ATS002", "ATS003", "ATS004"})

        sarif = to_sarif(report, tool_version=__version__)
        self.assertEqual(sarif["version"], "2.1.0")
        self.assertEqual(sarif["$schema"], "https://json.schemastore.org/sarif-2.1.0.json")
        run = sarif["runs"][0]
        self.assertEqual(run["tool"]["driver"]["name"], "ats-hiring-signals")
        self.assertEqual({r["id"] for r in run["tool"]["driver"]["rules"]}, {"ATS001", "ATS002", "ATS003", "ATS004"})
        self.assertEqual(len(run["results"]), len(report["findings"]))
        for res in run["results"]:
            loc = res["locations"][0]["physicalLocation"]
            uri = loc["artifactLocation"]["uri"]
            self.assertTrue(uri and "://" not in uri and not uri.startswith("/"))
            self.assertGreaterEqual(loc["region"]["startLine"], 1)
            self.assertTrue(res["partialFingerprints"]["primaryLocationLineHash"])

    def test_baseline_diff_detects_surge_new_geo_and_new_vp(self) -> None:
        baseline_jobs = [
            {
                "company": "Orbital Corp",
                "ats": "workday",
                "title": "Software Engineer",
                "department": "Engineering",
                "location": "New York, NY",
                "workplaceType": "onsite",
                "daysSincePosted": 20,
            },
            {
                "company": "Orbital Corp",
                "ats": "workday",
                "title": "Product Designer",
                "department": "Design",
                "location": "New York, NY",
                "workplaceType": "onsite",
                "daysSincePosted": 25,
            },
        ]
        current_jobs = baseline_jobs + [
            {
                "company": "Orbital Corp",
                "ats": "workday",
                "title": "VP of AI Engineering",
                "department": "AI",
                "location": "London, United Kingdom (Remote)",
                "workplaceType": "remote",
                "description": "Build PyTorch LLM pipelines with SOC 2 controls. $240,000 - $280,000 USD",
                "daysSincePosted": 2,
            },
            {
                "company": "Orbital Corp",
                "ats": "workday",
                "title": "Staff Machine Learning Engineer",
                "department": "AI",
                "location": "Remote - Germany",
                "workplaceType": "remote",
                "description": "Kubernetes & PyTorch inference.",
                "daysSincePosted": 3,
            },
            {
                "company": "Orbital Corp",
                "ats": "workday",
                "title": "Senior Security Engineer",
                "department": "Security",
                "location": "Remote - United States",
                "workplaceType": "remote",
                "description": "AppSec, IAM, SOC 2 Type II.",
                "daysSincePosted": 1,
            },
        ]
        report = analyze_snapshot(current_jobs, mode="local", baseline_payload=baseline_jobs, keywords=["PyTorch"])
        self.assertTrue(report["summary"]["baselineCompared"])
        diff = report["diff"]
        self.assertEqual(diff["totalRoleDelta"], 3)
        self.assertEqual(diff["newRolesCount"], 3)
        co_diff = diff["perCompany"]["orbital-corp"]
        self.assertEqual(co_diff["roleDelta"], 3)
        self.assertEqual(co_diff["departmentDeltas"]["AI"], 2)
        self.assertIn("United Kingdom", co_diff["newGeographies"])
        self.assertIn("Germany", co_diff["newGeographies"])
        self.assertEqual(co_diff["newExecutiveRoles"], ["VP of AI Engineering"])
        self.assertGreaterEqual(co_diff["remoteRatioDeltaPp"], 50)

        found_rules = {f["ruleId"] for f in report["findings"]}
        self.assertEqual(found_rules, {"ATS001", "ATS002", "ATS003", "ATS004"})

    def test_cli_demo_outputs_sarif_summary_and_fail_on_signals(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            out_md = td_path / "report.md"
            out_json = td_path / "snapshot.json"
            out_sarif = td_path / "signals.sarif"
            out_summary = td_path / "summary.md"
            gh_summary = td_path / "gh_step_summary.md"

            with patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(gh_summary)}, clear=False):
                rc = cli_main(
                    [
                        "--demo",
                        "--keywords",
                        "PyTorch,Kubernetes",
                        "--format",
                        "markdown",
                        "--out",
                        str(out_md),
                        "--json-out",
                        str(out_json),
                        "--sarif",
                        str(out_sarif),
                        "--summary-out",
                        str(out_summary),
                    ]
                )
            self.assertEqual(rc, 0)
            self.assertIn("Acme Cloud", out_md.read_text(encoding="utf-8"))
            self.assertIn("$5/mo free credit", gh_summary.read_text(encoding="utf-8"))
            self.assertIn("everlasting_card/ats-hiring-intent-mcp", out_summary.read_text(encoding="utf-8"))
            sarif = json.loads(out_sarif.read_text(encoding="utf-8"))
            self.assertEqual(sarif["version"], "2.1.0")
            uri = sarif["runs"][0]["results"][0]["locations"][0]["physicalLocation"]["artifactLocation"]["uri"]
            self.assertTrue(uri.endswith("report.md"), f"Expected report.md SARIF URI, got: {uri}")
            snap = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(snap["summary"]["totalJobs"], 12)

            # Verify --fail-on-signals returns exit code 1 when alerts fire
            rc_fail = cli_main(["--demo", "--no-github-summary", "--out", str(out_md), "--fail-on-signals"])
            self.assertEqual(rc_fail, 1)

    def test_cli_input_and_baseline_csv_and_json_formats(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            base_file = td_path / "prev.json"
            curr_file = td_path / "curr.json"
            out_csv = td_path / "diff.csv"
            out_json = td_path / "diff.json"

            jobs = get_demo_jobs()
            base_file.write_text(json.dumps(jobs[4:], indent=2), encoding="utf-8")
            curr_file.write_text(json.dumps(jobs, indent=2), encoding="utf-8")

            rc_csv = cli_main(
                [
                    "--input",
                    str(curr_file),
                    "--baseline",
                    str(base_file),
                    "--format",
                    "csv",
                    "--out",
                    str(out_csv),
                    "--no-github-summary",
                ]
            )
            self.assertEqual(rc_csv, 0)
            rows = list(csv.DictReader(io.StringIO(out_csv.read_text(encoding="utf-8"))))
            self.assertEqual(len(rows), 4)
            acme = next(r for r in rows if r["companySlug"] == "acme-cloud")
            self.assertEqual(acme["roleDelta"], "4")
            self.assertIn("ATS001", acme["alertRules"])

            rc_json = cli_main(
                [
                    "--input",
                    str(curr_file),
                    "--baseline",
                    str(base_file),
                    "--format",
                    "json",
                    "--out",
                    str(out_json),
                    "--no-github-summary",
                ]
            )
            self.assertEqual(rc_json, 0)
            parsed = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(parsed["diff"]["totalRoleDelta"], 4)

    def test_cli_live_mode_calls_apify_actor_and_handles_missing_token(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_json = Path(td) / "live.json"
            with patch.dict(os.environ, {}, clear=True):
                stderr_buf = io.StringIO()
                with patch("sys.stderr", stderr_buf):
                    rc_missing = cli_main(["--companies", "greenhouse:vercel", "--no-github-summary"])
                self.assertEqual(rc_missing, 1)
                self.assertIn("$5/mo", stderr_buf.getvalue())

            with patch.object(AtsHiringIntentClient, "run_batch_sync", return_value=get_demo_jobs()[:3]) as mocked:
                rc_live = cli_main(
                    [
                        "--companies",
                        "greenhouse:vercel,ashby:linear",
                        "--ats-urls",
                        "https://jobs.lever.co/outreach",
                        "--apify-token",
                        "test_token_123",
                        "--format",
                        "json",
                        "--out",
                        str(out_json),
                        "--no-github-summary",
                    ]
                )
            self.assertEqual(rc_live, 0)
            actor_payload = mocked.call_args[0][0]
            self.assertEqual(
                actor_payload["companies"],
                ["greenhouse:vercel", "ashby:linear", "https://jobs.lever.co/outreach"],
            )
            parsed = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(parsed["mode"], "live")
            self.assertEqual(parsed["summary"]["totalJobs"], 3)


class PackagingActionAndHygieneTests(unittest.TestCase):
    def test_action_yml_marketplace_constraints(self) -> None:
        action_text = (ROOT / "action.yml").read_text(encoding="utf-8")
        desc_match = re.search(r'^description:\s*"([^"]+)"', action_text, re.M)
        self.assertIsNotNone(desc_match, "action.yml must declare quoted description")
        assert desc_match is not None
        self.assertLessEqual(
            len(desc_match.group(1)),
            125,
            f"action.yml description exceeds GitHub Marketplace 125-char limit ({len(desc_match.group(1))})",
        )
        for required_token in (
            'name: "ATS Hiring Intent & Job Signals Monitor"',
            'author: "Everlasting Data Labs"',
            'icon: "briefcase"',
            'color: "blue"',
            'using: "composite"',
            "signal-count:",
            "total-jobs:",
            "report-path:",
            "sarif-path:",
        ):
            self.assertIn(required_token, action_text)

    def test_publish_workflow_has_strict_oidc_and_semver_tag_trigger(self) -> None:
        pub = (ROOT / ".github/workflows/publish-pypi.yml").read_text(encoding="utf-8")
        self.assertIn('"v*.*.*"', pub)
        self.assertIn("concurrency:", pub)
        self.assertIn("twine check --strict dist/*", pub)
        self.assertIn("id-token: write", pub)
        self.assertIn("name: pypi", pub)
        self.assertIn("pypa/gh-action-pypi-publish@release/v1", pub)

    def test_readme_has_no_broken_relative_links_for_pypi(self) -> None:
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for match in re.finditer(r"\]\(([^)]+)\)", readme):
            target = match.group(1).strip()
            self.assertTrue(
                target.startswith(("https://", "http://", "#")),
                f"README.md contains relative link that breaks on PyPI: {target}",
            )

    def test_all_json_recipes_valid_and_use_placeholders(self) -> None:
        json_files = sorted((ROOT / "recipes").rglob("*.json"))
        self.assertGreaterEqual(len(json_files), 6)
        for jf in json_files:
            data = json.loads(jf.read_text(encoding="utf-8"))
            self.assertIsInstance(data, dict, f"{jf} must parse as a JSON object")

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
            if (
                not path.is_file()
                or ".git" in path.parts
                or "__pycache__" in path.parts
                or path.name == "test_cookbook.py"
            ):
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for pattern, label in forbidden:
                self.assertIsNone(
                    re.search(pattern, text, re.I),
                    f"Hygiene failure ({label}) in {path.relative_to(ROOT)}",
                )


if __name__ == "__main__":
    unittest.main()
