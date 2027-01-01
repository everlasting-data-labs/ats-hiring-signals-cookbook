"""
CrewAI RevOps Research & Outbound Prioritization Crew backed by
everlasting_card/ats-hiring-intent-mcp.

Requires:
  pip install "ats-hiring-signals-cookbook[crewai]"
  export APIFY_TOKEN="apify_api_..."
  export OPENAI_API_KEY="sk-..."
"""

from __future__ import annotations

import json
from typing import List, Optional

from ats_signals_cookbook import AtsHiringIntentClient, rank_outbound_accounts


def build_revops_crew(target_companies: List[str], *, apify_token: Optional[str] = None):
    """Create a 2-agent CrewAI workflow: Hiring Signal Analyst -> Outbound Account Strategist."""
    from crewai import Agent, Crew, Process, Task
    from crewai.tools import BaseTool

    client = AtsHiringIntentClient(apify_token=apify_token)

    class AtsHiringSignalsTool(BaseTool):
        name: str = "ats_hiring_signals"
        description: str = (
            "Fetch live Greenhouse, Lever, Ashby, SmartRecruiters, Workable & Recruitee "
            "hiring-velocity and B2B buying-intent signals for comma-separated company slugs."
        )

        def _run(self, companies_csv: str) -> str:
            companies = [c.strip() for c in companies_csv.split(",") if c.strip()]
            raw = client.get_hiring_signals(companies=companies)
            ranked = rank_outbound_accounts(raw.get("signals", []))
            return json.dumps({"ranked_accounts": ranked}, indent=2)

    signal_tool = AtsHiringSignalsTool()

    analyst = Agent(
        role="RevOps Hiring-Signal Analyst",
        goal="Identify target B2B accounts experiencing hiring surges in AI, Enterprise Sales, or Security.",
        backstory=(
            "Specializes in extracting structured ATS career-board intelligence to spot high-intent "
            "buying windows before public funding or press announcements."
        ),
        tools=[signal_tool],
        verbose=True,
    )

    strategist = Agent(
        role="B2B Outbound Strategist",
        goal="Turn verified ATS hiring-intent flags and tech-stack demands into concise, signal-backed account briefs.",
        backstory="Writes factual, data-grounded RevOps account briefs anchored on live open roles and hiring velocity.",
        verbose=True,
    )

    research_task = Task(
        description=(
            f"Run ats_hiring_signals for: {', '.join(target_companies)}. "
            "Return the top-ranked accounts with hiringVelocityScore, buying-intent flags "
            "(isHiringAI, isScalingEnterpriseSales, isHiringSecurityCompliance), medianSalaryUsd, and topTechStack."
        ),
        expected_output="Structured JSON summary of ranked accounts and buying-intent triggers.",
        agent=analyst,
    )

    brief_task = Task(
        description=(
            "Create a concise executive RevOps brief ranking the top 3 highest-intent accounts "
            "and citing the exact open-role triggers and tech stack observed."
        ),
        expected_output="Markdown account prioritization table with concrete buying-intent evidence.",
        agent=strategist,
    )

    return Crew(
        agents=[analyst, strategist],
        tasks=[research_task, brief_task],
        process=Process.sequential,
        verbose=True,
    )


if __name__ == "__main__":
    crew = build_revops_crew(
        [
            "greenhouse:vercel",
            "ashby:linear",
            "lever:outreach",
            "smartrecruiters:Wise",
            "workable:huggingface",
            "recruitee:bunq",
        ]
    )
    print(crew.kickoff())
