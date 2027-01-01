"""
LangChain / LangGraph recipe for querying live ATS hiring signals across
Greenhouse, Lever, Ashby, SmartRecruiters, Workable, and Recruitee via
everlasting_card/ats-hiring-intent-mcp.

Supports:
  1. Native Streamable HTTP MCP via `langchain-mcp-adapters`
  2. Direct LangChain `StructuredTool` wrappers backed by `AtsHiringIntentClient`

Usage:
  export APIFY_TOKEN="apify_api_..."
  python3 recipes/langchain/hiring_intent_agent.py
"""

from __future__ import annotations

import asyncio
import json
import os
from typing import List, Optional

from ats_signals_cookbook import STANDBY_MCP_URL, AtsHiringIntentClient


def build_mcp_client_config(apify_token: Optional[str] = None) -> dict:
    """Return a MultiServerMCPClient config dict for langchain-mcp-adapters."""
    token = apify_token or os.environ.get("APIFY_TOKEN", "")
    if not token:
        raise ValueError("Set APIFY_TOKEN before connecting to ats-hiring-intent-mcp.")
    return {
        "ats_hiring_intent": {
            "transport": "streamable_http",
            "url": STANDBY_MCP_URL,
            "headers": {"Authorization": f"Bearer {token}"},
        }
    }


def build_langchain_tools(apify_token: Optional[str] = None):
    """
    Build LangChain StructuredTool wrappers backed by AtsHiringIntentClient.
    Requires `pip install langchain-core`.
    """
    from langchain_core.tools import StructuredTool

    client = AtsHiringIntentClient(apify_token=apify_token)

    def get_hiring_signals(companies: List[str]) -> str:
        """Fetch B2B buying-intent & hiring-velocity signals for target companies."""
        return json.dumps(client.get_hiring_signals(companies=companies), indent=2)

    def search_jobs(companies: List[str], keyword: str = "", remote_only: bool = False, limit: int = 20) -> str:
        """Search live normalized jobs across 6 ATS engines."""
        return json.dumps(
            client.search_jobs(
                companies=companies,
                keyword=keyword or None,
                remote_only=remote_only,
                limit=limit,
            ),
            indent=2,
        )

    def detect_ats(queries: List[str]) -> str:
        """Auto-detect whether companies use Greenhouse, Ashby, Lever, SmartRecruiters, Workable, or Recruitee."""
        return json.dumps(client.detect_ats(queries), indent=2)

    return [
        StructuredTool.from_function(
            func=get_hiring_signals,
            name="get_company_hiring_signals",
            description=(
                "Return B2B buying-intent triggers (isHiringAI, isScalingEnterpriseSales, "
                "isHiringSecurityCompliance, hiringVelocityScore, medianSalaryUsd) across 6 ATS engines."
            ),
        ),
        StructuredTool.from_function(
            func=search_jobs,
            name="search_ats_jobs",
            description="Search live ATS job postings filtered by keyword, remote status, and company board.",
        ),
        StructuredTool.from_function(
            func=detect_ats,
            name="detect_company_ats",
            description="Resolve bare company domains or names to live Greenhouse/Ashby/Lever/Workable/SmartRecruiters/Recruitee boards.",
        ),
    ]


async def load_mcp_tools_async(apify_token: Optional[str] = None):
    """Connect directly via langchain-mcp-adapters Streamable HTTP transport."""
    from langchain_mcp_adapters.client import MultiServerMCPClient

    mcp_client = MultiServerMCPClient(build_mcp_client_config(apify_token))
    return await mcp_client.get_tools()


if __name__ == "__main__":
    tools = asyncio.run(load_mcp_tools_async())
    print("Loaded MCP tools:", [t.name for t in tools])
