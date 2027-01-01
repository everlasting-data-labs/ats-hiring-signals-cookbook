# Clay HTTP API Enrichment Recipe: 6-ATS B2B Hiring-Intent Signals

Enrich any company table in **Clay** with real-time career-board hiring signals across **Greenhouse, Ashby, Lever, SmartRecruiters, Workable, and Recruitee**—without proxies or browser scrapers.

## Step 1: Add an HTTP API Column in Clay

Create a new **HTTP API** enrichment column in your Clay Companies table:

* **Method:** `GET`
* **Endpoint:**
  ```
  https://everlasting-card--ats-hiring-intent-mcp.apify.actor/api/signals?companies={{Company Domain}}
  ```
  *(Pass either a bare domain like `stripe.com`, a company slug like `linear`, or an explicit prefix like `greenhouse:vercel`.)*
* **Headers:**
  ```json
  {
    "Authorization": "Bearer YOUR_APIFY_API_TOKEN",
    "Accept": "application/json"
  }
  ```

## Step 2: Map Buying-Intent Columns

Extract these fields directly from `signals[0]` into Clay columns:

| Clay Column | JSON Path | Use Case |
| :--- | :--- | :--- |
| `ATS Platform` | `signals[0].ats` | Segment by startup vs. enterprise ATS |
| `Hiring Velocity Score` | `signals[0].hiringVelocityScore` | `0–100` momentum score |
| `Hiring Surge` | `signals[0].hiringSurge` | Boolean trigger for high-velocity outbound |
| `Open Roles (Total / 7d)` | `signals[0].totalOpenRoles` / `signals[0].postedLast7Days` | Volume & freshness filter |
| `Hiring AI/ML` | `signals[0].isHiringAI` (`aiRolesCount`) | Trigger AI-infra & LLM tooling outreach |
| `Scaling Enterprise Sales` | `signals[0].isScalingEnterpriseSales` (`enterpriseSalesRolesCount`) | Trigger RevOps, CPQ, enablement & sales-tech outreach |
| `Hiring Security/Compliance` | `signals[0].isHiringSecurityCompliance` (`securityRolesCount`) | Trigger SOC 2, AppSec & GRC outreach |
| `Hiring Data Infra` | `signals[0].isHiringDataInfra` (`dataInfraRolesCount`) | Trigger warehouse, ETL & observability outreach |
| `Median USD Salary` | `signals[0].medianSalaryUsd` | Budget / ACV qualification proxy |
| `Buying-Intent Summary` | `signals[0].buyingIntentSummary` | Drop directly into Claygent / personalized first lines |

## Step 3: Optional Batch Mode for 100+ Accounts

For bulk weekly table refreshes (up to 25,000 normalized jobs per run on paid Apify plans; 25 sample jobs on Free plans), call the Apify Synchronous Batch API:

* **Method:** `POST`
* **Endpoint:**
  ```
  https://api.apify.com/v2/acts/everlasting_card~ats-hiring-intent-mcp/run-sync-get-dataset-items
  ```
* **Headers:** `Authorization: Bearer YOUR_APIFY_API_TOKEN`, `Content-Type: application/json`
* **Body:** See [sample-clay-http-column.json](./sample-clay-http-column.json).
