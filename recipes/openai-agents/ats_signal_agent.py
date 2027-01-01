"""
OpenAI Agents SDK recipe connecting directly to everlasting_card/ats-hiring-intent-mcp
over Streamable HTTP MCP (/mcp).

All 4 MCP tools carry official readOnlyHint=true annotations:
  - search_ats_jobs
  - get_company_hiring_signals
  - detect_company_ats
  - list_curated_companies

Requires:
  pip install "ats-hiring-signals-cookbook[openai]"
  export APIFY_TOKEN="apify_api_..."
  export OPENAI_API_KEY="sk-..."
"""

from __future__ import annotations

import asyncio
import os
from typing import Optional

from ats_signals_cookbook import STANDBY_MCP_URL


def build_mcp_server_params(apify_token: Optional[str] = None) -> dict:
    """Return params dict for OpenAI Agents SDK MCPServerStreamableHttp."""
    token = apify_token or os.environ.get("APIFY_TOKEN", "")
    if not token:
        raise ValueError("Set APIFY_TOKEN before connecting to ats-hiring-intent-mcp.")
    return {
        "url": STANDBY_MCP_URL,
        "headers": {"Authorization": f"Bearer {token}"},
        "timeout": 30,
    }


async def run_hiring_intent_query(prompt: str, *, model: str = "gpt-4.1-mini") -> str:
    """Run an OpenAI Agents SDK agent with live ATS hiring-intent MCP tools."""
    from agents import Agent, Runner
    from agents.mcp import MCPServerStreamableHttp

    async with MCPServerStreamableHttp(
        name="ats-hiring-intent-mcp",
        params=build_mcp_server_params(),
        cache_tools_list=True,
    ) as server:
        agent = Agent(
            name="ATS Hiring Intent Researcher",
            model=model,
            instructions=(
                "You are a B2B RevOps and recruiting intelligence analyst. "
                "Use detect_company_ats to resolve unknown domains, get_company_hiring_signals "
                "for account-level buying-intent metrics, and search_ats_jobs for specific openings."
            ),
            mcp_servers=[server],
        )
        result = await Runner.run(agent, prompt)
        return str(result.final_output)


if __name__ == "__main__":
    output = asyncio.run(
        run_hiring_intent_query(
            "Compare B2B buying-intent signals for greenhouse:vercel, ashby:linear, and smartrecruiters:Wise. "
            "Highlight AI hiring, enterprise sales expansion, security roles, and median salaries."
        )
    )
    print(output)
