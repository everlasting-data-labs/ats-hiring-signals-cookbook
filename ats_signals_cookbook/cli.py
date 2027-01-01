"""Command-line interface for ats-hiring-signals-cookbook."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional

from .client import AtsApiError, AtsHiringIntentClient, rank_outbound_accounts, signals_to_csv


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ats-signals",
        description=(
            "Query live Greenhouse, Lever, Ashby, SmartRecruiters, Workable & Recruitee jobs "
            "and B2B buying-intent signals via everlasting_card/ats-hiring-intent-mcp."
        ),
    )
    parser.add_argument(
        "--token",
        default=None,
        help="Apify API token (defaults to APIFY_TOKEN environment variable).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # detect
    p_det = sub.add_parser("detect", help="Auto-detect ATS platforms across 6 engines for domains/slugs.")
    p_det.add_argument("--queries", nargs="+", required=True, help="Company slugs or domains (e.g. stripe.com linear wise).")

    # signals
    p_sig = sub.add_parser("signals", help="Fetch & rank B2B hiring-intent signals (JSON or CRM/Clay CSV).")
    p_sig.add_argument("--companies", nargs="*", help="ATS boards or bare slugs (e.g. greenhouse:vercel ashby:linear).")
    p_sig.add_argument(
        "--preset",
        choices=["ai_leaders", "dev_tools", "fintech", "enterprise", "all_curated"],
        default=None,
        help="Built-in curated company pack.",
    )
    p_sig.add_argument("--min-velocity", type=int, default=0, help="Minimum hiringVelocityScore (0-100).")
    p_sig.add_argument("--surge-only", action="store_true", help="Keep only companies with hiringSurge=true.")
    p_sig.add_argument(
        "--require-flag",
        action="append",
        choices=[
            "isHiringAI",
            "isScalingEnterpriseSales",
            "isHiringSecurityCompliance",
            "isHiringDataInfra",
            "isHiringExecutiveLeadership",
        ],
        default=[],
        help="Require specific B2B buying-intent trigger flag(s).",
    )
    p_sig.add_argument("--format", choices=["json", "csv"], default="json", help="Output format.")
    p_sig.add_argument("--out", default=None, help="Optional file path to write output.")

    # jobs
    p_jobs = sub.add_parser("jobs", help="Search live normalized ATS job postings.")
    p_jobs.add_argument("--companies", nargs="*", help="ATS boards or bare slugs.")
    p_jobs.add_argument(
        "--preset",
        choices=["ai_leaders", "dev_tools", "fintech", "enterprise", "all_curated"],
        default=None,
    )
    p_jobs.add_argument("--keyword", default=None, help="Case-insensitive keyword filter.")
    p_jobs.add_argument("--remote-only", action="store_true", help="Return remote jobs only.")
    p_jobs.add_argument("--location", default=None, help="Location substring filter (e.g. Europe, United States).")
    p_jobs.add_argument("--posted-within-days", type=int, default=None, help="Freshness window in days.")
    p_jobs.add_argument("--limit", type=int, default=25, help="Max jobs to return (1-200).")

    # mcp-tools
    sub.add_parser("mcp-tools", help="List live MCP tools and readOnlyHint annotations from /mcp.")

    # mcp-call
    p_mcp = sub.add_parser("mcp-call", help="Invoke an MCP tool over Streamable HTTP JSON-RPC 2.0.")
    p_mcp.add_argument(
        "--tool",
        required=True,
        choices=[
            "search_ats_jobs",
            "get_company_hiring_signals",
            "detect_company_ats",
            "list_curated_companies",
        ],
    )
    p_mcp.add_argument("--args", default="{}", help="JSON string of tool arguments.")

    # batch-run
    p_batch = sub.add_parser("batch-run", help="Run a synchronous Pay-Per-Event Apify batch scrape.")
    p_batch.add_argument("--companies", nargs="+", required=True, help="ATS boards or slugs.")
    p_batch.add_argument("--max-jobs-per-company", type=int, default=10)
    p_batch.add_argument("--max-total-jobs", type=int, default=25)
    p_batch.add_argument("--remote-only", action="store_true")
    p_batch.add_argument("--max-charge-usd", type=float, default=None)

    return parser


def _emit(text: str, out_path: Optional[str]) -> None:
    if out_path:
        Path(out_path).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
        if not text.endswith("\n"):
            sys.stdout.write("\n")


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        client = AtsHiringIntentClient(apify_token=args.token)

        if args.command == "detect":
            res = client.detect_ats(args.queries)
            _emit(json.dumps(res, indent=2), None)
            return 0

        if args.command == "signals":
            res = client.get_hiring_signals(companies=args.companies, preset=args.preset)
            ranked = rank_outbound_accounts(
                res.get("signals", []),
                require_surge=args.surge_only,
                min_velocity=args.min_velocity,
                required_flags=args.require_flag,
            )
            if args.format == "csv":
                _emit(signals_to_csv(ranked), args.out)
            else:
                out_obj = {
                    "boardsChecked": res.get("boardsChecked", 0),
                    "boardsSucceeded": res.get("boardsSucceeded", 0),
                    "matchedAccounts": len(ranked),
                    "signals": ranked,
                    "failedBoards": res.get("failedBoards", []),
                }
                _emit(json.dumps(out_obj, indent=2), args.out)
            return 0

        if args.command == "jobs":
            res = client.search_jobs(
                companies=args.companies,
                preset=args.preset,
                keyword=args.keyword,
                remote_only=args.remote_only,
                location_contains=args.location,
                posted_within_days=args.posted_within_days,
                limit=args.limit,
            )
            _emit(json.dumps(res, indent=2), None)
            return 0

        if args.command == "mcp-tools":
            tools = client.mcp_list_tools()
            _emit(json.dumps({"tools": tools}, indent=2), None)
            return 0

        if args.command == "mcp-call":
            tool_args = json.loads(args.args)
            res = client.mcp_call_tool(args.tool, tool_args)
            _emit(json.dumps(res, indent=2), None)
            return 0

        if args.command == "batch-run":
            actor_input = {
                "companies": args.companies,
                "remoteOnly": args.remote_only,
                "computeHiringSignals": True,
                "maxJobsPerCompany": args.max_jobs_per_company,
                "maxTotalJobs": args.max_total_jobs,
            }
            items = client.run_batch_sync(actor_input, max_total_charge_usd=args.max_charge_usd)
            _emit(json.dumps(items, indent=2), None)
            return 0

        parser.error(f"Unknown command: {args.command}")
        return 2
    except (ValueError, AtsApiError, json.JSONDecodeError) as exc:
        sys.stderr.write(f"Error: {exc}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
