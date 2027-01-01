"""Zero-dependency Python client & RevOps toolkit for ats-hiring-intent-mcp."""

from .client import (
    ACTOR_ID,
    APIFY_API_BASE,
    STANDBY_BASE_URL,
    STANDBY_MCP_URL,
    AtsApiError,
    AtsHiringIntentClient,
    rank_outbound_accounts,
    signals_to_csv,
)

__all__ = [
    "ACTOR_ID",
    "APIFY_API_BASE",
    "STANDBY_BASE_URL",
    "STANDBY_MCP_URL",
    "AtsApiError",
    "AtsHiringIntentClient",
    "rank_outbound_accounts",
    "signals_to_csv",
]
__version__ = "1.0.0"
