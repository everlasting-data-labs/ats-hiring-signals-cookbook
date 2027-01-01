"""Zero-dependency Python SDK, CLI, and SARIF/GitHub Actions monitor for ATS hiring signals."""

__version__ = "0.1.0"

from .analyzer import (
    RULE_DEFINITIONS,
    SignalFinding,
    analyze_snapshot,
    compute_baseline_diff,
    evaluate_signal_findings,
    get_demo_jobs,
    normalize_job,
)
from .client import (
    ACTOR_ID,
    APIFY_ACTOR_URL,
    APIFY_API_BASE,
    APIFY_FREE_TIER_HINT,
    STANDBY_BASE_URL,
    STANDBY_MCP_URL,
    AtsApiError,
    AtsHiringIntentClient,
    rank_outbound_accounts,
    signals_to_csv,
)
from .reporting import (
    append_github_step_summary,
    to_csv,
    to_json,
    to_markdown,
    to_sarif,
)

__all__ = [
    "__version__",
    "ACTOR_ID",
    "APIFY_ACTOR_URL",
    "APIFY_API_BASE",
    "APIFY_FREE_TIER_HINT",
    "STANDBY_BASE_URL",
    "STANDBY_MCP_URL",
    "RULE_DEFINITIONS",
    "SignalFinding",
    "AtsApiError",
    "AtsHiringIntentClient",
    "analyze_snapshot",
    "compute_baseline_diff",
    "evaluate_signal_findings",
    "get_demo_jobs",
    "normalize_job",
    "rank_outbound_accounts",
    "signals_to_csv",
    "append_github_step_summary",
    "to_csv",
    "to_json",
    "to_markdown",
    "to_sarif",
]
