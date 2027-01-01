"""
Output formatters for `ats-hiring-signals`:
  - JSON (`to_json`)
  - CRM/Clay CSV (`to_csv`)
  - Rich Markdown & GitHub Actions Step Summary (`to_markdown`, `append_github_step_summary`)
  - SARIF 2.1.0 for GitHub Code Scanning (`to_sarif`)
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from .analyzer import RULE_DEFINITIONS
from .client import APIFY_ACTOR_URL, CSV_SIGNAL_COLUMNS

REPORT_CSV_COLUMNS = CSV_SIGNAL_COLUMNS + ["alertCount", "alertRules", "roleDelta"]
REPO_URL = "https://github.com/everlasting-data-labs/ats-hiring-signals-cookbook"


def to_json(report: Dict[str, Any], *, include_jobs: bool = False) -> str:
    """Serialize an analysis report as pretty-printed JSON."""
    payload = dict(report)
    if not include_jobs:
        payload.pop("jobs", None)
    return json.dumps(payload, indent=2)


def to_csv(report: Dict[str, Any]) -> str:
    """Serialize analyzed company signals into CRM/Clay-ready CSV."""
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=REPORT_CSV_COLUMNS, extrasaction="ignore")
    writer.writeheader()
    for co in report.get("companies", []):
        row = dict(co)
        top_stack = co.get("topTechStack") or []
        if isinstance(top_stack, list):
            row["topTechStack"] = "; ".join(
                f"{item.get('tech')} ({item.get('count')})" if isinstance(item, dict) else str(item)
                for item in top_stack[:8]
            )
        rules = co.get("alertRules") or []
        if isinstance(rules, list):
            row["alertRules"] = "; ".join(str(r) for r in rules)
        writer.writerow(row)
    return buf.getvalue()


def _escape_md(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def to_markdown(report: Dict[str, Any]) -> str:
    """Render a crisp Markdown report suitable for terminals & `$GITHUB_STEP_SUMMARY`."""
    summary = report.get("summary", {})
    companies = report.get("companies", [])
    findings = report.get("findings", [])
    diff = report.get("diff")
    mode = str(report.get("mode", "local"))

    lines: List[str] = [
        "## ATS Hiring Intent & Job Signals Report",
        "",
        (
            f"**Mode:** `{mode}` · "
            f"**Companies:** `{summary.get('companiesAnalyzed', 0)}` · "
            f"**Open Jobs:** `{summary.get('totalJobs', 0)}` · "
            f"**Signals Triggered:** `{summary.get('signalCount', 0)}` · "
            f"**Surging:** `{summary.get('surgingCompanies', 0)}` · "
            f"**Remote Share:** `{summary.get('remoteRatioPct', 0)}%`"
        ),
        "",
    ]

    if companies:
        has_delta = bool(diff)
        if has_delta:
            lines.extend([
                "| Company | ATS | Open Roles | Delta | Velocity | Surge | AI/ML | Security | VP/Exec | Remote % | Top Stack |",
                "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |",
            ])
        else:
            lines.extend([
                "| Company | ATS | Open Roles | Velocity | Surge | AI/ML | Security | VP/Exec | Remote % | Top Stack |",
                "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |",
            ])

        for co in companies:
            stack = ", ".join(
                (t["tech"] if isinstance(t, dict) else str(t))
                for t in (co.get("topTechStack") or [])[:4]
            ) or "—"
            surge_badge = "SURGE" if co.get("hiringSurge") else "steady"
            if has_delta:
                rd = int(co.get("roleDelta") or 0)
                delta_str = f"+{rd}" if rd > 0 else str(rd)
                lines.append(
                    f"| **{_escape_md(co['companyName'])}** | `{_escape_md(co.get('ats', ''))}` | "
                    f"{co.get('totalOpenRoles', 0)} | `{delta_str}` | "
                    f"`{co.get('hiringVelocityScore', 0)}/100` | `{surge_badge}` | "
                    f"{co.get('aiRolesCount', 0)} | {co.get('securityRolesCount', 0)} | "
                    f"{co.get('executiveRolesCount', 0)} | {co.get('remoteRatioPct', 0)}% | "
                    f"{_escape_md(stack)} |"
                )
            else:
                lines.append(
                    f"| **{_escape_md(co['companyName'])}** | `{_escape_md(co.get('ats', ''))}` | "
                    f"{co.get('totalOpenRoles', 0)} | "
                    f"`{co.get('hiringVelocityScore', 0)}/100` | `{surge_badge}` | "
                    f"{co.get('aiRolesCount', 0)} | {co.get('securityRolesCount', 0)} | "
                    f"{co.get('executiveRolesCount', 0)} | {co.get('remoteRatioPct', 0)}% | "
                    f"{_escape_md(stack)} |"
                )
    else:
        lines.append("_No companies matched the selected filters._")

    lines.append("")
    if findings:
        lines.extend([
            "### Triggered Hiring-Intent Signals",
            "",
            "| Rule | Level | Company | Details |",
            "| :--- | :---: | :--- | :--- |",
        ])
        for f in findings:
            lines.append(
                f"| `{f['ruleId']}` | `{str(f['severity']).upper()}` | "
                f"**{_escape_md(f['companyName'])}** | {_escape_md(f['message'])} |"
            )
    else:
        lines.append("### Triggered Hiring-Intent Signals\n\nNo ATS001–ATS004 alerts triggered for this snapshot.")

    if diff:
        delta_total = int(diff.get("totalRoleDelta") or 0)
        sign = "+" if delta_total > 0 else ""
        lines.extend([
            "",
            "### Baseline Diff Highlights",
            "",
            (
                f"- **Net Role Change:** `{sign}{delta_total}` "
                f"(`{diff.get('newRolesCount', 0)}` new postings, `{diff.get('closedRolesCount', 0)}` closed)"
            ),
        ])
        if diff.get("newCompanies"):
            lines.append(f"- **Newly Tracked Companies:** {', '.join(diff['newCompanies'])}")
        for cd in (diff.get("perCompany") or {}).values():
            if cd.get("newGeographies"):
                lines.append(
                    f"- **{cd['companyName']} New Geographies:** {', '.join(cd['newGeographies'])}"
                )

    lines.extend([
        "",
        (
            f"> **Need live automated ATS scraping across Greenhouse, Lever, Ashby, SmartRecruiters, Workable & Recruitee?** "
            f"Run with `--apify-token` backed by [`everlasting_card/ats-hiring-intent-mcp`]({APIFY_ACTOR_URL}) — "
            f"Apify's free Starter plan includes **$5/mo free credit (no credit card required)**."
        ),
        "",
    ])
    return "\n".join(lines)


def _sarif_level(severity: str) -> str:
    sev = severity.lower()
    if sev == "error":
        return "error"
    if sev == "warning":
        return "warning"
    return "note"


def _fingerprint(rule_id: str, company_slug: str, message: str) -> str:
    raw = f"{rule_id}:{company_slug}:{message}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:32]


def to_sarif(report: Dict[str, Any], *, tool_version: str = "0.1.0") -> Dict[str, Any]:
    """Build a valid SARIF 2.1.0 document for GitHub Code Scanning."""
    rules: List[Dict[str, Any]] = []
    for rule_id, meta in RULE_DEFINITIONS.items():
        rules.append({
            "id": rule_id,
            "name": meta["name"],
            "shortDescription": {"text": meta["shortDescription"]},
            "fullDescription": {"text": meta["fullDescription"]},
            "helpUri": f"{REPO_URL}#hiring-intent-signal-rules",
            "help": {"text": meta["help"]},
            "defaultConfiguration": {"level": meta["defaultLevel"]},
            "properties": {"tags": meta["tags"]},
        })

    results: List[Dict[str, Any]] = []
    for f in report.get("findings", []):
        uri = str(f.get("artifactUri") or "ats-hiring-signals-report.json").replace("\\", "/").lstrip("/")
        if not uri or "://" in uri:
            uri = "ats-hiring-signals-report.json"
        line = max(1, int(f.get("line") or 1))
        results.append({
            "ruleId": f["ruleId"],
            "level": _sarif_level(str(f.get("severity", "note"))),
            "message": {"text": f["message"]},
            "locations": [
                {
                    "physicalLocation": {
                        "artifactLocation": {"uri": uri},
                        "region": {"startLine": line},
                    }
                }
            ],
            "partialFingerprints": {
                "primaryLocationLineHash": _fingerprint(
                    str(f["ruleId"]), str(f.get("companySlug", "")), str(f["message"])
                )
            },
            "properties": {
                "companyName": f.get("companyName"),
                "companySlug": f.get("companySlug"),
                "ats": f.get("ats"),
                "evidence": f.get("evidence", {}),
            },
        })

    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "ats-hiring-signals",
                        "version": tool_version,
                        "informationUri": REPO_URL,
                        "rules": rules,
                    }
                },
                "results": results,
            }
        ],
    }


def append_github_step_summary(markdown_text: str, *, summary_path: Optional[str] = None) -> bool:
    """Append Markdown summary to `$GITHUB_STEP_SUMMARY` when running inside GitHub Actions."""
    target = summary_path or os.environ.get("GITHUB_STEP_SUMMARY", "").strip()
    if not target:
        return False
    p = Path(target)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as fh:
        fh.write(markdown_text)
        if not markdown_text.endswith("\n"):
            fh.write("\n")
    return True
