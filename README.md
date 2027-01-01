# ats-hiring-signals — ATS Hiring Intent CLI, Python SDK & GitHub Action

[![PyPI](https://img.shields.io/pypi/v/ats-hiring-signals?color=3776AB&logo=pypi&logoColor=white)](https://pypi.org/project/ats-hiring-signals/)
[![Apify Actor](https://img.shields.io/badge/Apify%20Store-ats--hiring--intent--mcp-00C26E?logo=apify)](https://apify.com/everlasting_card/ats-hiring-intent-mcp)
[![Glama MCP Score](https://glama.ai/mcp/connectors/io.github.everlasting-data-labs/ats-hiring-intent-mcp/badges/score.svg)](https://glama.ai/mcp/connectors/io.github.everlasting-data-labs/ats-hiring-intent-mcp)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](https://github.com/everlasting-data-labs/ats-hiring-signals-cookbook/blob/main/LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://github.com/everlasting-data-labs/ats-hiring-signals-cookbook/blob/main/pyproject.toml)

Track **competitor hiring surges**, **VP/executive leadership hires**, **AI & security tech-stack shifts**, and **new geography / remote-work expansion** across **6 live Applicant Tracking Systems** (**Greenhouse, Lever, Ashby, SmartRecruiters, Workable & Recruitee**) via a zero-dependency Python CLI, SDK, SARIF 2.1.0 alerts, or scheduled **GitHub Actions**.

* **Zero runtime dependencies** (pure Python 3.10+ stdlib)
* **Offline-ready:** evaluate local job exports (`--input jobs.json`, including custom/Workday exports) and diff against `--baseline prev.json` with **zero API key**
* **Live multi-ATS scraping:** backed by [`everlasting_card/ats-hiring-intent-mcp`](https://apify.com/everlasting_card/ats-hiring-intent-mcp) on **Apify's FREE `$5/mo` Starter credit (no credit card required)**
* **CI & Code Scanning native:** emits **Markdown**, **JSON**, **CRM/Clay CSV**, **SARIF 2.1.0**, and automatic **`$GITHUB_STEP_SUMMARY`** tables

---

## 30-Second Quickstart (No API Key Needed)

```bash
pip install ats-hiring-signals

# 1. Run built-in multi-ATS demo immediately (offline, zero auth)
ats-hiring-signals --demo

# 2. Emit SARIF 2.1.0 + JSON snapshot + Markdown summary
ats-hiring-signals --demo --sarif signals.sarif --json-out snapshot.json --summary-out summary.md

# 3. Diff local jobs JSON against a saved baseline & exit 1 if alerts fire
ats-hiring-signals --input current_jobs.json --baseline last_week.json --keywords PyTorch,Kubernetes --fail-on-signals
```

### Live Multi-ATS Scraping (Free `$5/mo` Apify Starter Credit)

> **Free Tier Included:** Live scraping connects to our pure-HTTP, zero-proxy Apify Actor [`everlasting_card/ats-hiring-intent-mcp`](https://apify.com/everlasting_card/ats-hiring-intent-mcp). Apify's free Starter plan gives you **$5/mo in free credits with no credit card required** (and Free accounts also get up to 25 normalized jobs per batch run + full `HIRING_SIGNALS` reports).

```bash
export APIFY_TOKEN="apify_api_YOUR_TOKEN"

# Scrape live Greenhouse, Ashby, Lever, SmartRecruiters, Workable & Recruitee boards
ats-hiring-signals \
  --companies greenhouse:vercel ashby:linear lever:outreach smartrecruiters:Wise workable:huggingface recruitee:bunq \
  --baseline last_week.json \
  --json-out this_week.json \
  --sarif hiring-signals.sarif \
  --format markdown

# Or pass direct public ATS URLs or a built-in curated pack
ats-hiring-signals --ats-urls https://boards.greenhouse.io/vercel https://jobs.ashbyhq.com/linear --format csv --out outbound.csv
ats-hiring-signals --preset ai_leaders --surge-only --format json
```

---

## GitHub Actions Quickstart (Scheduled Competitor Hiring Radar)

Add a weekly scheduled workflow to track competitor career boards, post rich Markdown scorecards to the workflow summary, and surface `ATS001`–`ATS004` findings in **GitHub Security -> Code Scanning**:

```yaml
name: Weekly Competitor Hiring Signals

on:
  schedule:
    - cron: "0 13 * * 1" # Mondays at 13:00 UTC
  workflow_dispatch:

permissions:
  contents: read
  security-events: write

jobs:
  hiring-signals:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - name: Monitor ATS hiring signals
        id: ats
        uses: everlasting-data-labs/ats-hiring-signals-cookbook@v0.1.0
        with:
          # Use live Apify scraping (free $5/mo Starter credit, no CC required)
          # or set `demo: "true"` / `input-file: "jobs.json"` for zero-auth offline runs.
          companies: |
            greenhouse:vercel
            ashby:linear
            lever:outreach
            smartrecruiters:Wise
          apify-token: ${{ secrets.APIFY_TOKEN }}
          keywords: "PyTorch,Kubernetes,SOC 2,MCP"
          output-format: "markdown"
          output-file: "hiring-signals.md"
          sarif-file: "hiring-signals.sarif"
          fail-on-signals: "false"

      - name: Upload hiring-intent alerts to GitHub Code Scanning
        uses: github/codeql-action/upload-sarif@v3
        with:
          sarif_file: ${{ steps.ats.outputs.sarif-path }}
          category: "ats-hiring-signals"
```

### Action Inputs & Outputs

| Input | Default | Description |
| :--- | :--- | :--- |
| `companies` | `""` | Comma- or newline-separated ATS boards (`greenhouse:vercel`, `ashby:linear`, `lever:outreach`, `smartrecruiters:Wise`, `workable:huggingface`, `recruitee:bunq`) |
| `ats-urls` | `""` | Comma- or newline-separated public ATS career board URLs |
| `preset` | `""` | Curated pack: `ai_leaders`, `dev_tools`, `fintech`, `enterprise`, or `all_curated` |
| `apify-token` | `""` | Apify API token (free `$5/mo` Starter credit, no CC required). Leave blank for offline mode |
| `input-file` | `""` | Local normalized jobs or signals JSON file (zero auth) |
| `baseline-file` | `""` | Previous snapshot JSON to diff headcount, departments, leadership hires & geographies |
| `demo` | `"false"` | Set `"true"` to run the built-in multi-ATS offline demo |
| `keywords` | `""` | Comma- or newline-separated watched tech/role keywords flagged in `ATS003` |
| `output-format` | `"markdown"` | Primary report format: `markdown`, `json`, or `csv` |
| `output-file` | `""` | Optional file path to write the formatted report |
| `sarif-file` | `""` | Optional file path to write SARIF 2.1.0 alerts |
| `fail-on-signals` | `"false"` | Set `"true"` to exit with code `1` when any signal triggers |

| Output | Description |
| :--- | :--- |
| `signal-count` | Total `ATS001`–`ATS004` hiring-intent alerts triggered |
| `total-jobs` | Total open job postings analyzed |
| `report-path` | Generated report file path (when `output-file` is set) |
| `sarif-path` | Generated SARIF 2.1.0 file path (when `sarif-file` is set) |

---

## Hiring-Intent Signal Rules (`ATS001`–`ATS004`)

| Rule ID | Name | Default Level | Trigger Condition |
| :--- | :--- | :---: | :--- |
| `ATS001` | `CompetitorHiringSurge` | `warning` | Velocity score `>= 65`, 7-day posting burst, or `>= 25%` / `+3` role expansion (or `+2` in a single department) vs `--baseline` |
| `ATS002` | `LeadershipExecutiveHire` | `warning` | Open C-suite (`CTO`, `CISO`, `CRO`, `CFO`), `VP`, `Director`, or `Head of` role (highlights newly added roles vs `--baseline`) |
| `ATS003` | `AiSecurityStackSignal` | `note` / `warning` | Active AI/ML roles, Security/AppSec/SOC 2 roles, or custom `--keywords` match with extracted tech stack |
| `ATS004` | `GeographyRemoteExpansion` | `note` | New hiring geographies vs `--baseline`, `>= +15pp` remote share jump, or multi-region/remote-first expansion |

---

## Python SDK & Standby MCP Subcommands

Import from either `ats_hiring_signals` or `ats_signals_cookbook`:

```python
from ats_hiring_signals import (
    AtsHiringIntentClient,
    analyze_snapshot,
    get_demo_jobs,
    rank_outbound_accounts,
    signals_to_csv,
    to_sarif,
)

# 1. Offline evaluation + SARIF 2.1.0 generation (zero token)
report = analyze_snapshot(get_demo_jobs(), mode="demo", keywords=["PyTorch", "MCP"])
sarif_doc = to_sarif(report)

# 2. Live multi-ATS Standby REST & Streamable HTTP MCP client (reads APIFY_TOKEN)
client = AtsHiringIntentClient()
resp = client.get_hiring_signals(
    companies=["greenhouse:vercel", "ashby:linear", "smartrecruiters:Wise", "workable:huggingface"]
)
top_accounts = rank_outbound_accounts(resp["signals"], min_velocity=30)
csv_text = signals_to_csv(top_accounts)
```

Direct Apify Standby & MCP subcommands remain fully supported:

```bash
ats-hiring-signals detect --queries stripe.com linear wise huggingface bunq
ats-hiring-signals signals --preset ai_leaders --surge-only --require-flag isHiringAI
ats-hiring-signals jobs --preset dev_tools --keyword "Engineer" --remote-only --posted-within-days 7 --limit 25
ats-hiring-signals mcp-tools
ats-hiring-signals mcp-call --tool get_company_hiring_signals --args '{"companies":["greenhouse:vercel","ashby:linear"]}'
```

---

## Included AI-Agent, MCP & RevOps Recipes

| Integration | File | Transport / Mode |
| :--- | :--- | :--- |
| **Claude Desktop** | [`recipes/mcp-clients/claude-desktop.json`](https://github.com/everlasting-data-labs/ats-hiring-signals-cookbook/blob/main/recipes/mcp-clients/claude-desktop.json) | `mcp-remote` -> Standby `/mcp` |
| **Cursor** | [`recipes/mcp-clients/cursor-mcp.json`](https://github.com/everlasting-data-labs/ats-hiring-signals-cookbook/blob/main/recipes/mcp-clients/cursor-mcp.json) | Native Streamable HTTP `/mcp` |
| **Windsurf** | [`recipes/mcp-clients/windsurf-mcp.json`](https://github.com/everlasting-data-labs/ats-hiring-signals-cookbook/blob/main/recipes/mcp-clients/windsurf-mcp.json) | Native Streamable HTTP `/mcp` |
| **Apify Hosted MCP Router** | [`recipes/mcp-clients/apify-hosted-mcp.json`](https://github.com/everlasting-data-labs/ats-hiring-signals-cookbook/blob/main/recipes/mcp-clients/apify-hosted-mcp.json) | `https://mcp.apify.com/?tools=everlasting_card/ats-hiring-intent-mcp` |
| **LangChain / LangGraph** | [`recipes/langchain/hiring_intent_agent.py`](https://github.com/everlasting-data-labs/ats-hiring-signals-cookbook/blob/main/recipes/langchain/hiring_intent_agent.py) | `langchain-mcp-adapters` + `StructuredTool` |
| **CrewAI** | [`recipes/crewai/revops_hiring_crew.py`](https://github.com/everlasting-data-labs/ats-hiring-signals-cookbook/blob/main/recipes/crewai/revops_hiring_crew.py) | 2-agent RevOps Research + Outbound Crew |
| **OpenAI Agents SDK** | [`recipes/openai-agents/ats_signal_agent.py`](https://github.com/everlasting-data-labs/ats-hiring-signals-cookbook/blob/main/recipes/openai-agents/ats_signal_agent.py) | `MCPServerStreamableHttp` |
| **Clay Enrichment** | [`recipes/clay/clay-http-api-enrichment.md`](https://github.com/everlasting-data-labs/ats-hiring-signals-cookbook/blob/main/recipes/clay/clay-http-api-enrichment.md) | Standby `/api/signals` + Batch Sync JSON |
| **n8n Workflow** | [`recipes/n8n/ats-hiring-surge-alert-workflow.json`](https://github.com/everlasting-data-labs/ats-hiring-signals-cookbook/blob/main/recipes/n8n/ats-hiring-surge-alert-workflow.json) | Importable Weekly Hiring-Surge Webhook/Slack Alert |

---

## Transparent Apify Pricing & Free Starter Tier

[`everlasting_card/ats-hiring-intent-mcp`](https://apify.com/everlasting_card/ats-hiring-intent-mcp) runs purely over public ATS JSON endpoints (`256 MB` RAM, no proxies or headless browsers):

* **Free Apify Starter Plan:** **$5/mo free platform credit (no credit card required)**; Free accounts receive up to **25 normalized jobs per batch run** plus full `HIRING_SIGNALS` reports.
* **Paid Apify Plans (Pay-Per-Event):** `$1.00 / 1K` normalized jobs (Bronze `$0.90`, Silver `$0.75`, Gold+ `$0.60 / 1K`), `$0.003–$0.005` per company hiring-signal report, and `$0.0018–$0.003` per Standby `/mcp` or REST query.
* **Agentic Prepaid Access:** Autonomous AI agents can acquire prepaid tokens at `https://agi.apify.com`.

## License

MIT — Copyright (c) 2026–2027 Everlasting Data Labs.
