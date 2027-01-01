"""
Zero-dependency Python client for Everlasting Data Labs' ATS Jobs & Hiring Intent MCP Actor
(https://apify.com/everlasting_card/ats-hiring-intent-mcp).

Supports all three live access patterns:
  1. Apify Standby REST API (/api/jobs, /api/signals, /api/detect-ats, /api/curated)
  2. Apify Standby Streamable HTTP MCP JSON-RPC 2.0 (/mcp)
  3. Apify Synchronous Batch Run (/v2/acts/everlasting_card~ats-hiring-intent-mcp/run-sync-get-dataset-items)
"""

from __future__ import annotations

import csv
import io
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, Iterable, List, Optional, Sequence

ACTOR_ID = "everlasting_card~ats-hiring-intent-mcp"
APIFY_ACTOR_URL = "https://apify.com/everlasting_card/ats-hiring-intent-mcp"
APIFY_API_BASE = "https://api.apify.com/v2"
STANDBY_BASE_URL = "https://everlasting-card--ats-hiring-intent-mcp.apify.actor"
STANDBY_MCP_URL = f"{STANDBY_BASE_URL}/mcp"

APIFY_FREE_TIER_HINT = (
    "Need an Apify token? Apify's free Starter plan includes $5/mo free credit "
    f"(no credit card required): {APIFY_ACTOR_URL} — or run offline with `--demo` or `--input <jobs.json>`."
)

CSV_SIGNAL_COLUMNS = [
    "companyName",
    "companySlug",
    "ats",
    "hiringVelocityScore",
    "hiringSurge",
    "totalOpenRoles",
    "postedLast7Days",
    "postedLast30Days",
    "isHiringAI",
    "aiRolesCount",
    "aiRolesPct",
    "isScalingEnterpriseSales",
    "enterpriseSalesRolesCount",
    "isHiringSecurityCompliance",
    "securityRolesCount",
    "isHiringDataInfra",
    "dataInfraRolesCount",
    "isHiringExecutiveLeadership",
    "executiveRolesCount",
    "remoteRatioPct",
    "medianSalaryUsd",
    "topTechStack",
    "buyingIntentSummary",
    "boardUrl",
]


class AtsApiError(RuntimeError):
    """Raised when the Apify Standby, MCP, or Batch API returns an error."""

    def __init__(self, message: str, status_code: Optional[int] = None, body: Optional[str] = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.body = body


class AtsHiringIntentClient:
    """
    Lightweight, stdlib-only client for `everlasting_card/ats-hiring-intent-mcp` across
    6 ATS engines (Greenhouse, Lever, Ashby, SmartRecruiters, Workable, Recruitee).
    """

    def __init__(
        self,
        apify_token: Optional[str] = None,
        *,
        actor_id: str = ACTOR_ID,
        standby_base_url: str = STANDBY_BASE_URL,
        apify_api_base: str = APIFY_API_BASE,
        timeout: int = 60,
        user_agent: str = "ats-hiring-signals/0.1.0",
    ) -> None:
        token = (apify_token or os.environ.get("APIFY_TOKEN") or "").strip()
        if not token:
            raise ValueError(
                "Missing Apify API token. Pass --apify-token / apify_token=... or set the APIFY_TOKEN "
                f"environment variable. {APIFY_FREE_TIER_HINT}"
            )
        if timeout <= 0:
            raise ValueError("timeout must be a positive integer (seconds).")
        self.apify_token = token
        self.actor_id = actor_id.strip().replace("/", "~")
        self.standby_base_url = standby_base_url.rstrip("/")
        self.apify_api_base = apify_api_base.rstrip("/")
        self.timeout = int(timeout)
        self.user_agent = user_agent

    def _request_json(
        self,
        method: str,
        url: str,
        *,
        payload: Optional[Dict[str, Any]] = None,
        extra_headers: Optional[Dict[str, str]] = None,
        use_bearer: bool = True,
    ) -> Any:
        headers = {
            "User-Agent": self.user_agent,
            "Accept": "application/json",
        }
        if use_bearer:
            headers["Authorization"] = f"Bearer {self.apify_token}"
        if extra_headers:
            headers.update(extra_headers)

        data: Optional[bytes] = None
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"

        req = urllib.request.Request(url, data=data, headers=headers, method=method.upper())
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw.strip() else {}
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            if exc.code in (401, 403):
                raise AtsApiError(
                    f"HTTP {exc.code} authentication failed for Apify API. Verify your APIFY_TOKEN is valid. "
                    f"{APIFY_FREE_TIER_HINT}",
                    status_code=exc.code,
                    body=err_body,
                ) from exc
            raise AtsApiError(
                f"HTTP {exc.code} calling {method.upper()} {url}: {err_body[:300]}",
                status_code=exc.code,
                body=err_body,
            ) from exc
        except urllib.error.URLError as exc:
            raise AtsApiError(f"Network error calling {url}: {exc.reason}") from exc
        except TimeoutError as exc:
            raise AtsApiError(f"Request timed out after {self.timeout}s calling {url}") from exc

    # ------------------------------------------------------------------
    # 1. Standby REST Endpoints (low-latency real-time queries)
    # ------------------------------------------------------------------

    def health(self) -> Dict[str, Any]:
        """Return Standby server health, version, and supported ATS engines."""
        return self._request_json("GET", f"{self.standby_base_url}/health")

    def list_curated(self, *, sector: str = "all", ats: str = "all") -> Dict[str, Any]:
        """List the 35 built-in verified company boards by sector or ATS engine."""
        qs = urllib.parse.urlencode({"sector": sector, "ats": ats})
        return self._request_json("GET", f"{self.standby_base_url}/api/curated?{qs}")

    def detect_ats(self, queries: Sequence[str]) -> Dict[str, Any]:
        """Auto-detect which of the 6 ATS engines each company/domain uses."""
        cleaned = [q.strip() for q in queries if q.strip()]
        if not cleaned:
            raise ValueError("queries must contain at least one company slug or domain.")
        qs = urllib.parse.urlencode({"query": ",".join(cleaned[:15])})
        return self._request_json("GET", f"{self.standby_base_url}/api/detect-ats?{qs}")

    def get_hiring_signals(
        self,
        *,
        companies: Optional[Sequence[str]] = None,
        preset: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Fetch B2B account buying-intent and hiring-velocity signals."""
        params: Dict[str, str] = {}
        if companies:
            params["companies"] = ",".join(c.strip() for c in companies if c.strip())
        if preset:
            params["preset"] = preset
        if not params:
            raise ValueError("Provide either companies=[...] or preset=...")
        qs = urllib.parse.urlencode(params)
        return self._request_json("GET", f"{self.standby_base_url}/api/signals?{qs}")

    def search_jobs(
        self,
        *,
        companies: Optional[Sequence[str]] = None,
        preset: Optional[str] = None,
        keyword: Optional[str] = None,
        remote_only: bool = False,
        location_contains: Optional[str] = None,
        posted_within_days: Optional[int] = None,
        limit: int = 40,
    ) -> Dict[str, Any]:
        """Search and filter live normalized job postings over Standby REST."""
        params: Dict[str, str] = {"limit": str(max(1, min(200, int(limit))))}
        if companies:
            params["companies"] = ",".join(c.strip() for c in companies if c.strip())
        if preset:
            params["preset"] = preset
        if keyword:
            params["keyword"] = keyword
        if remote_only:
            params["remoteOnly"] = "true"
        if location_contains:
            params["locationContains"] = location_contains
        if posted_within_days is not None and posted_within_days > 0:
            params["postedWithinDays"] = str(int(posted_within_days))
        qs = urllib.parse.urlencode(params)
        return self._request_json("GET", f"{self.standby_base_url}/api/jobs?{qs}")

    # ------------------------------------------------------------------
    # 2. Streamable HTTP MCP JSON-RPC 2.0 (/mcp)
    # ------------------------------------------------------------------

    def mcp_rpc(self, method: str, params: Optional[Dict[str, Any]] = None, request_id: int = 1) -> Dict[str, Any]:
        """Send a stateless Streamable HTTP JSON-RPC 2.0 request to /mcp."""
        body: Dict[str, Any] = {"jsonrpc": "2.0", "id": request_id, "method": method}
        if params is not None:
            body["params"] = params
        resp = self._request_json(
            "POST",
            f"{self.standby_base_url}/mcp",
            payload=body,
            extra_headers={"Accept": "application/json, text/event-stream"},
        )
        if isinstance(resp, dict) and "error" in resp:
            raise AtsApiError(f"MCP error on {method}: {resp['error']}")
        return resp

    def mcp_list_tools(self) -> List[Dict[str, Any]]:
        """List all MCP tools and annotations exposed by ats-hiring-intent-mcp."""
        resp = self.mcp_rpc("tools/list", {})
        return list(resp.get("result", {}).get("tools", []))

    def mcp_call_tool(self, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """Invoke a named MCP tool and parse its JSON text content payload."""
        resp = self.mcp_rpc("tools/call", {"name": tool_name, "arguments": arguments})
        result = resp.get("result", {})
        content = result.get("content", [])
        if content and isinstance(content[0], dict) and "text" in content[0]:
            text = content[0]["text"]
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                return {"rawText": text}
        return result

    # ------------------------------------------------------------------
    # 3. Apify Synchronous Batch Run (Pay-Per-Event dataset items)
    # ------------------------------------------------------------------

    def run_batch_sync(
        self,
        actor_input: Dict[str, Any],
        *,
        memory_mbytes: int = 256,
        timeout_secs: int = 120,
        max_total_charge_usd: Optional[float] = None,
    ) -> List[Dict[str, Any]]:
        """
        Execute a synchronous Pay-Per-Event batch run and return normalized dataset items.
        Uses Apify's tilde '~' actor identifier syntax (`everlasting_card~ats-hiring-intent-mcp`).
        """
        params: Dict[str, str] = {
            "memory": str(memory_mbytes),
            "timeout": str(timeout_secs),
        }
        if max_total_charge_usd is not None:
            params["maxTotalChargeUsd"] = f"{max_total_charge_usd:.4f}"
        qs = urllib.parse.urlencode(params)
        url = f"{self.apify_api_base}/acts/{self.actor_id}/run-sync-get-dataset-items?{qs}"
        result = self._request_json("POST", url, payload=actor_input, use_bearer=True)
        return result if isinstance(result, list) else []


def rank_outbound_accounts(
    signals: Iterable[Dict[str, Any]],
    *,
    require_surge: bool = False,
    min_velocity: int = 0,
    required_flags: Optional[Sequence[str]] = None,
) -> List[Dict[str, Any]]:
    """
    Filter and rank company hiring-intent signals for B2B outbound prioritization.

    Scoring boosts companies exhibiting simultaneous velocity + AI, Enterprise Sales,
    Security/Compliance, Data Infra, or Executive hiring triggers.
    """
    req_flags = list(required_flags or [])
    scored: List[Dict[str, Any]] = []
    for sig in signals:
        velocity = int(sig.get("hiringVelocityScore") or 0)
        if velocity < min_velocity:
            continue
        if require_surge and not sig.get("hiringSurge"):
            continue
        if any(not sig.get(flag) for flag in req_flags):
            continue

        trigger_bonus = (
            (15 if sig.get("isHiringAI") else 0)
            + (15 if sig.get("isScalingEnterpriseSales") else 0)
            + (10 if sig.get("isHiringSecurityCompliance") else 0)
            + (10 if sig.get("isHiringDataInfra") else 0)
            + (10 if sig.get("isHiringExecutiveLeadership") else 0)
            + (10 if sig.get("hiringSurge") else 0)
        )
        enriched = dict(sig)
        enriched["outboundPriorityScore"] = min(100, velocity + trigger_bonus // 2)
        scored.append(enriched)

    scored.sort(
        key=lambda x: (
            int(x.get("outboundPriorityScore", 0)),
            int(x.get("hiringVelocityScore", 0)),
            int(x.get("postedLast7Days", 0)),
        ),
        reverse=True,
    )
    return scored


def signals_to_csv(signals: Sequence[Dict[str, Any]]) -> str:
    """Serialize company hiring-intent signals into CRM/Clay-ready CSV text."""
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=CSV_SIGNAL_COLUMNS, extrasaction="ignore")
    writer.writeheader()
    for sig in signals:
        row = dict(sig)
        top_stack = sig.get("topTechStack") or []
        if isinstance(top_stack, list):
            row["topTechStack"] = "; ".join(
                f"{item.get('tech')} ({item.get('count')})" if isinstance(item, dict) else str(item)
                for item in top_stack[:8]
            )
        writer.writerow(row)
    return buf.getvalue()
