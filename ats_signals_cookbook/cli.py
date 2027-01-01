"""
Command-line interface for `ats-hiring-signals` (and backward-compatible `ats-signals`).

Supports two ergonomic workflows:
  1. Primary monitor / analyze workflow (offline `--demo` / `--input`, optional `--baseline`
     diffing, live Apify Actor runs via `--companies` / `--ats-urls` / `--preset`, rich
     JSON/Markdown/CSV/SARIF 2.1.0 output, automatic `$GITHUB_STEP_SUMMARY`, `--fail-on-signals`).
  2. Direct Apify Standby / MCP subcommands (`detect`, `signals`, `jobs`, `mcp-tools`,
     `mcp-call`, `batch-run`) preserved for 100% backward compatibility.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, List, Optional, Sequence

from . import __version__
from .analyzer import analyze_snapshot, get_demo_jobs
from .client import (
    ACTOR_ID,
    APIFY_ACTOR_URL,
    AtsApiError,
    AtsHiringIntentClient,
    rank_outbound_accounts,
    signals_to_csv,
)
from .reporting import append_github_step_summary, to_csv, to_json, to_markdown, to_sarif

LEGACY_SUBCOMMANDS = frozenset({"detect", "signals", "jobs", "mcp-tools", "mcp-call", "batch-run"})


def _split_multi_values(raw_items: Optional[Sequence[str]]) -> List[str]:
    """Accept space-, comma-, or newline-separated CLI / GitHub Actions values."""
    out: List[str] = []
    for item in raw_items or []:
        for line in str(item).splitlines():
            for part in line.split(","):
                cleaned = part.strip()
                if cleaned:
                    out.append(cleaned)
    return out


def _detect_legacy_subcommand(argv: Sequence[str]) -> Optional[str]:
    """Return the legacy subcommand name if argv invokes one, else None."""
    i = 0
    while i < len(argv):
        tok = argv[i]
        if tok in {"--token", "--apify-token", "--actor-id"}:
            i += 2
            continue
        if tok.startswith(("--token=", "--apify-token=", "--actor-id=")):
            i += 1
            continue
        if tok.startswith("-"):
            return None
        if tok in LEGACY_SUBCOMMANDS:
            return tok
        return None
    return None


def _write_text(path_str: str, content: str) -> Path:
    path = Path(path_str)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _emit(text: str, out_path: Optional[str]) -> None:
    if out_path:
        _write_text(out_path, text)
    else:
        sys.stdout.write(text)
        if not text.endswith("\n"):
            sys.stdout.write("\n")


def _load_json_file(path_str: str, *, label: str) -> Any:
    path = Path(path_str)
    if not path.is_file():
        raise ValueError(f"{label} file not found: {path_str}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in {label} file '{path_str}': {exc}") from exc


def build_monitor_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ats-hiring-signals",
        description=(
            "Monitor B2B hiring surges, leadership hires, AI/security tech-stack shifts, and "
            "geography/remote expansion across Greenhouse, Lever, Ashby, SmartRecruiters, "
            "Workable & Recruitee — offline (--demo / --input) or live via Apify."
        ),
        epilog=(
            "Live Apify & MCP subcommands (also supported):\n"
            "  detect | signals | jobs | mcp-tools | mcp-call | batch-run\n\n"
            f"Live Apify Actor (free $5/mo Starter credit, no CC required): {APIFY_ACTOR_URL}"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("-V", "--version", action="version", version=f"%(prog)s {__version__}")

    src_group = parser.add_argument_group("Input Sources (pick offline --demo/--input or live Apify targets)")
    src_group.add_argument(
        "--demo",
        action="store_true",
        help="Run completely offline on the built-in multi-ATS demo dataset (zero API token required).",
    )
    src_group.add_argument(
        "--input",
        dest="input_file",
        default=None,
        help="Path to local JSON file of normalized jobs or hiring signals (zero API token required).",
    )
    src_group.add_argument(
        "--companies",
        nargs="+",
        default=None,
        help="Live ATS targets (e.g. greenhouse:vercel ashby:linear lever:outreach smartrecruiters:Wise).",
    )
    src_group.add_argument(
        "--ats-urls",
        nargs="+",
        default=None,
        help="Live public ATS career board URLs (e.g. https://boards.greenhouse.io/vercel).",
    )
    src_group.add_argument(
        "--preset",
        choices=["ai_leaders", "dev_tools", "fintech", "enterprise", "all_curated"],
        default=None,
        help="Live curated company preset on everlasting_card/ats-hiring-intent-mcp.",
    )

    apify_group = parser.add_argument_group("Live Apify Actor Options")
    apify_group.add_argument(
        "--apify-token",
        "--token",
        dest="apify_token",
        default=None,
        help="Apify API token (defaults to APIFY_TOKEN env var; free $5/mo Starter credit, no CC required).",
    )
    apify_group.add_argument(
        "--actor-id",
        default=ACTOR_ID,
        help=f"Apify Actor ID in tilde syntax (default: {ACTOR_ID}).",
    )
    apify_group.add_argument(
        "--live-mode",
        choices=["batch", "standby"],
        default="batch",
        help="Apify execution mode for live runs: 'batch' REST dataset items (default) or 'standby' REST signals.",
    )
    apify_group.add_argument(
        "--timeout",
        type=int,
        default=90,
        help="HTTP timeout in seconds for live Apify API requests (default: 90).",
    )
    apify_group.add_argument(
        "--max-jobs-per-company",
        type=int,
        default=50,
        help="Max jobs per company for live batch runs (default: 50).",
    )
    apify_group.add_argument(
        "--max-total-jobs",
        type=int,
        default=150,
        help="Max total jobs for live batch runs (default: 150; Apify Free plan caps at 25/run).",
    )

    eval_group = parser.add_argument_group("Signal Filtering & Baseline Diffing")
    eval_group.add_argument(
        "--baseline",
        default=None,
        help="Optional path to previous snapshot JSON (jobs or report) to compute surges, deltas & new geos.",
    )
    eval_group.add_argument(
        "--keywords",
        nargs="+",
        default=None,
        help="Watched tech/role keywords to highlight in ATS003 alerts (space- or comma-separated).",
    )
    eval_group.add_argument("--remote-only", action="store_true", help="Restrict analysis to remote job postings.")
    eval_group.add_argument("--min-velocity", type=int, default=0, help="Minimum hiringVelocityScore (0-100).")
    eval_group.add_argument("--surge-only", action="store_true", help="Keep only companies with hiringSurge=true.")

    out_group = parser.add_argument_group("Output, SARIF 2.1.0 & CI Integration")
    out_group.add_argument(
        "--format",
        choices=["markdown", "json", "csv"],
        default="markdown",
        help="Primary output format written to stdout or --out (default: markdown).",
    )
    out_group.add_argument(
        "--out",
        "--output-file",
        dest="output_file",
        default=None,
        help="Optional file path to write the primary formatted report.",
    )
    out_group.add_argument(
        "--json-out",
        default=None,
        help="Optional path to write full JSON snapshot (ideal for saving as next run's --baseline).",
    )
    out_group.add_argument(
        "--sarif",
        default=None,
        help="Optional file path to emit a valid SARIF 2.1.0 report for GitHub Code Scanning.",
    )
    out_group.add_argument(
        "--summary-out",
        default=None,
        help="Optional file path to write the rich Markdown summary table.",
    )
    out_group.add_argument(
        "--no-github-summary",
        action="store_true",
        help="Disable automatic appending to $GITHUB_STEP_SUMMARY when running in GitHub Actions.",
    )
    out_group.add_argument(
        "--fail-on-signals",
        action="store_true",
        help="Return exit code 1 when one or more ATS001-ATS004 hiring-intent signals are triggered.",
    )
    return parser


def build_parser() -> argparse.ArgumentParser:
    """Build the legacy subcommand parser (backward-compatible with existing scripts & tests)."""
    parser = argparse.ArgumentParser(
        prog="ats-signals",
        description=(
            "Query live Greenhouse, Lever, Ashby, SmartRecruiters, Workable & Recruitee jobs "
            "and B2B buying-intent signals via everlasting_card/ats-hiring-intent-mcp."
        ),
    )
    parser.add_argument(
        "--token",
        "--apify-token",
        dest="token",
        default=None,
        help="Apify API token (defaults to APIFY_TOKEN environment variable).",
    )
    parser.add_argument(
        "--actor-id",
        default=ACTOR_ID,
        help=f"Apify Actor ID in tilde syntax (default: {ACTOR_ID}).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_det = sub.add_parser("detect", help="Auto-detect ATS platforms across 6 engines for domains/slugs.")
    p_det.add_argument("--queries", nargs="+", required=True, help="Company slugs or domains (e.g. stripe.com linear wise).")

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

    sub.add_parser("mcp-tools", help="List live MCP tools and readOnlyHint annotations from /mcp.")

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

    p_batch = sub.add_parser("batch-run", help="Run a synchronous Pay-Per-Event Apify batch scrape.")
    p_batch.add_argument("--companies", nargs="+", required=True, help="ATS boards or slugs.")
    p_batch.add_argument("--max-jobs-per-company", type=int, default=10)
    p_batch.add_argument("--max-total-jobs", type=int, default=25)
    p_batch.add_argument("--remote-only", action="store_true")
    p_batch.add_argument("--max-charge-usd", type=float, default=None)

    return parser


def _run_legacy(argv: List[str]) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    client = AtsHiringIntentClient(apify_token=args.token, actor_id=args.actor_id)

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


def _run_monitor(argv: List[str]) -> int:
    parser = build_monitor_parser()
    args = parser.parse_args(argv)

    companies = _split_multi_values(args.companies)
    ats_urls = _split_multi_values(args.ats_urls)
    live_targets = companies + ats_urls
    keywords = _split_multi_values(args.keywords)

    has_live = bool(live_targets or args.preset)
    if not (args.demo or args.input_file or has_live):
        parser.error(
            "Specify an input source: --demo, --input <jobs.json>, --companies <boards>, "
            "--ats-urls <urls>, or --preset <pack>."
        )

    baseline_payload = _load_json_file(args.baseline, label="Baseline") if args.baseline else None

    if args.input_file:
        mode = "local"
        raw_payload = _load_json_file(args.input_file, label="Input")
    elif args.demo:
        mode = "demo"
        raw_payload = get_demo_jobs()
    else:
        mode = "live"
        client = AtsHiringIntentClient(
            apify_token=args.apify_token,
            actor_id=args.actor_id,
            timeout=args.timeout,
        )
        if args.live_mode == "standby":
            raw_payload = client.get_hiring_signals(
                companies=live_targets or None,
                preset=args.preset,
            )
        else:
            actor_input: dict[str, Any] = {
                "companies": live_targets,
                "remoteOnly": args.remote_only,
                "computeHiringSignals": True,
                "maxJobsPerCompany": max(1, int(args.max_jobs_per_company)),
                "maxTotalJobs": max(1, int(args.max_total_jobs)),
            }
            if args.preset:
                actor_input["preset"] = args.preset
            if keywords:
                actor_input["keywords"] = keywords
            raw_payload = client.run_batch_sync(actor_input, timeout_secs=max(30, int(args.timeout)))

    artifact_uri: Optional[str] = None
    for candidate in (args.input_file, args.output_file, args.json_out):
        if not candidate:
            continue
        cand_path = Path(candidate)
        if candidate == args.json_out and cand_path.is_absolute() and str(cand_path).startswith(("/tmp/", "/var/tmp/")):
            continue
        try:
            artifact_uri = cand_path.resolve().relative_to(Path.cwd().resolve()).as_posix()
        except ValueError:
            artifact_uri = cand_path.as_posix().lstrip("/")
        break

    report = analyze_snapshot(
        raw_payload,
        mode=mode,
        baseline_payload=baseline_payload,
        keywords=keywords,
        remote_only=args.remote_only,
        min_velocity=args.min_velocity,
        surge_only=args.surge_only,
        input_path=args.input_file,
        artifact_uri=artifact_uri,
    )

    markdown_text = to_markdown(report)
    if args.format == "json":
        rendered = to_json(report, include_jobs=False)
    elif args.format == "csv":
        rendered = to_csv(report)
    else:
        rendered = markdown_text

    _emit(rendered, args.output_file)

    if args.json_out:
        _write_text(args.json_out, to_json(report, include_jobs=True))

    if args.summary_out:
        _write_text(args.summary_out, markdown_text)

    if not args.no_github_summary:
        append_github_step_summary(markdown_text)

    if args.sarif:
        sarif_doc = to_sarif(report, tool_version=__version__)
        _write_text(args.sarif, json.dumps(sarif_doc, indent=2) + "\n")

    signal_count = int(report["summary"]["signalCount"])
    if args.fail_on_signals and signal_count > 0:
        return 1
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    try:
        if _detect_legacy_subcommand(raw_argv) is not None:
            return _run_legacy(raw_argv)
        return _run_monitor(raw_argv)
    except (ValueError, AtsApiError, json.JSONDecodeError) as exc:
        sys.stderr.write(f"Error: {exc}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
