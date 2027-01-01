# ATS Hiring Signals Cookbook & MCP Examples

[![Apify Actor](https://img.shields.io/badge/Apify%20Store-ats--hiring--intent--mcp-00C26E?logo=apify)](https://apify.com/everlasting_card/ats-hiring-intent-mcp)
[![Glama MCP Score](https://glama.ai/mcp/connectors/io.github.everlasting-data-labs/ats-hiring-intent-mcp/badges/score.svg)](https://glama.ai/mcp/connectors/io.github.everlasting-data-labs/ats-hiring-intent-mcp)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)

Production-ready **Python SDK, CLI, MCP client configs, AI-agent integrations (LangChain, CrewAI, OpenAI Agents SDK), Clay HTTP enrichment columns, and importable n8n workflows** for extracting live job postings and **B2B hiring-intent signals** across **6 Applicant Tracking Systems**:

* **Greenhouse** (`greenhouse:<slug>`)
* **Ashby** (`ashby:<slug>`)
* **Lever** (`lever:<slug>`)
* **SmartRecruiters** (`smartrecruiters:<slug>`)
* **Workable** (`workable:<slug>`)
* **Recruitee** (`recruitee:<slug>`)

Powered by the pure-HTTP, zero-proxy Standby MCP & Pay-Per-Event Apify Actor [`everlasting_card/ats-hiring-intent-mcp`](https://apify.com/everlasting_card/ats-hiring-intent-mcp) (`v1.2.1`, `256 MB` RAM, 4 read-only annotated MCP tools).

---

## Why Use Direct ATS Signals for RevOps & Recruiting?

Job aggregators lag by days, strip department structure, and sit behind anti-bot walls. Public ATS JSON boards publish source-of-truth openings directly from company career pages, surfacing concrete buying-intent triggers:

| Signal Field | Description | RevOps / Recruiting Use Case |
| :--- | :--- | :--- |
| `hiringVelocityScore` (`0–100`) & `hiringSurge` | Composite velocity score based on 7d/30d opening volume & acceleration | Prioritize rapidly scaling accounts for weekly outbound |
| `isHiringAI` (`aiRolesCount`, `aiRolesPct`) | Precision-filtered AI/ML engineering hiring flag | Route AI infrastructure, observability, and LLM-eval offers |
| `isScalingEnterpriseSales` (`enterpriseSalesRolesCount`) | Account Executive / Enterprise Sales / RevOps expansion flag | Trigger sales-tech, CPQ, enablement, and data enrichment plays |
| `isHiringSecurityCompliance` (`securityRolesCount`) | AppSec / SOC 2 / GRC / InfoSec hiring flag | Trigger security, compliance, and penetration-testing outreach |
| `isHiringDataInfra` (`dataInfraRolesCount`) | Data Engineering / Analytics / Platform hiring flag | Trigger warehouse, ELT, and data-governance plays |
| `medianSalaryUsd` & `remoteRatioPct` | Disclosed USD midpoint salary & remote-work share | Qualify ACV budget tier & engineering comp benchmarks |
| `topTechStack` | 60+ extracted stack keywords across job postings | Personalize outbound with verified live stack demand |

---

## Quickstart (Zero-Dependency Python CLI)

No third-party dependencies are required for the core SDK and CLI (Python 3.9+ stdlib only).

```bash
export APIFY_TOKEN="apify_api_YOUR_TOKEN"

# 1. Auto-detect which ATS platform companies use (parallel 6-ATS probe)
python3 -m ats_signals_cookbook detect --queries stripe.com linear wise huggingface bunq

# 2. Rank B2B hiring-intent accounts and export CRM/Clay-ready CSV
python3 -m ats_signals_cookbook signals \
  --companies greenhouse:vercel ashby:linear lever:outreach smartrecruiters:Wise workable:huggingface recruitee:bunq \
  --format csv \
  --out outbound_accounts.csv

# 3. Filter for accounts actively surging AND hiring AI/ML engineers
python3 -m ats_signals_cookbook signals --preset ai_leaders --surge-only --require-flag isHiringAI

# 4. Search live normalized remote roles posted in the last 7 days
python3 -m ats_signals_cookbook jobs --preset dev_tools --keyword "Engineer" --remote-only --posted-within-days 7 --limit 25

# 5. Inspect live MCP tools (all 4 carry readOnlyHint=true)
python3 -m ats_signals_cookbook mcp-tools

# 6. Call an MCP tool directly over Streamable HTTP JSON-RPC 2.0
python3 -m ats_signals_cookbook mcp-call \
  --tool get_company_hiring_signals \
  --args '{"companies":["greenhouse:vercel","ashby:linear"]}'
```

### Python SDK Example

```python
from ats_signals_cookbook import AtsHiringIntentClient, rank_outbound_accounts, signals_to_csv

client = AtsHiringIntentClient()  # Reads APIFY_TOKEN from env

resp = client.get_hiring_signals(
    companies=["greenhouse:vercel", "ashby:linear", "smartrecruiters:Wise", "workable:huggingface"]
)
top_accounts = rank_outbound_accounts(resp["signals"], min_velocity=30)

for acct in top_accounts:
    print(f"{acct['companyName']} ({acct['ats']}): score={acct['hiringVelocityScore']} | {acct['buyingIntentSummary']}")

csv_payload = signals_to_csv(top_accounts)
```

---

## Included Recipes

| Integration | File | Transport / Mode |
| :--- | :--- | :--- |
| **Claude Desktop** | [`recipes/mcp-clients/claude-desktop.json`](recipes/mcp-clients/claude-desktop.json) | `mcp-remote` → Standby `/mcp` |
| **Cursor** | [`recipes/mcp-clients/cursor-mcp.json`](recipes/mcp-clients/cursor-mcp.json) | Native Streamable HTTP `/mcp` |
| **Windsurf** | [`recipes/mcp-clients/windsurf-mcp.json`](recipes/mcp-clients/windsurf-mcp.json) | Native Streamable HTTP `/mcp` |
| **Apify Hosted MCP Router** | [`recipes/mcp-clients/apify-hosted-mcp.json`](recipes/mcp-clients/apify-hosted-mcp.json) | `https://mcp.apify.com/?tools=everlasting_card/ats-hiring-intent-mcp` |
| **LangChain / LangGraph** | [`recipes/langchain/hiring_intent_agent.py`](recipes/langchain/hiring_intent_agent.py) | `langchain-mcp-adapters` + `StructuredTool` |
| **CrewAI** | [`recipes/crewai/revops_hiring_crew.py`](recipes/crewai/revops_hiring_crew.py) | 2-agent RevOps Research + Outbound Crew |
| **OpenAI Agents SDK** | [`recipes/openai-agents/ats_signal_agent.py`](recipes/openai-agents/ats_signal_agent.py) | `MCPServerStreamableHttp` |
| **Clay Enrichment** | [`recipes/clay/clay-http-api-enrichment.md`](recipes/clay/clay-http-api-enrichment.md) | Standby `/api/signals` + Batch Sync JSON |
| **n8n Workflow** | [`recipes/n8n/ats-hiring-surge-alert-workflow.json`](recipes/n8n/ats-hiring-surge-alert-workflow.json) | Importable Weekly Hiring-Surge Webhook/Slack Alert |

---

## Transparent Pricing & Free Sample Tier

`everlasting_card/ats-hiring-intent-mcp` runs on Apify's Pay-Per-Event model with no proxy surcharges:

* **Free Apify Plan:** Up to **25 normalized jobs per batch run** plus full `HIRING_SIGNALS` reports for immediate schema validation.
* **Paid Apify Plans:** `$1.00 / 1K` normalized jobs (Bronze `$0.90`, Silver `$0.75`, Gold+ `$0.60 / 1K`), `$0.003–$0.005` per company hiring-signal report, and `$0.0018–$0.003` per Standby `/mcp` or REST query.
* **Agentic Prepaid Access:** Autonomous AI agents without an Apify account can acquire prepaid tokens at `https://agi.apify.com`.

---

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```

---

## Topics

`greenhouse-api` · `lever-api` · `ashby` · `smartrecruiters` · `workable` · `recruitee` · `hiring-signals` · `sales-intelligence` · `revops` · `mcp-server` · `apify`

## License

MIT — Copyright (c) 2026–2027 Everlasting Data Labs.
