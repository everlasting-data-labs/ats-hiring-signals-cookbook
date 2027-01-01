"""
Zero-dependency offline & live ATS hiring-intent analyzer, baseline diff engine,
and deterministic demo dataset for `ats-hiring-signals`.

Works completely offline on:
  - Apify dataset JSON exports from `everlasting_card/ats-hiring-intent-mcp`
  - Standby `/api/jobs` or `/api/signals` JSON snapshots
  - Any custom normalized job JSON list (from Greenhouse, Lever, Ashby,
    SmartRecruiters, Workable, Recruitee, Workday exports, etc.)
  - Built-in realistic demo dataset (`--demo`)
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .client import rank_outbound_accounts

SCHEMA_VERSION = "1.0"

# ---------------------------------------------------------------------------
# Classification regexes (aligned with everlasting_card/ats-hiring-intent-mcp)
# ---------------------------------------------------------------------------

_AI_ROLE_RE = re.compile(
    r"\b(ai|ml|machine learning|deep learning|llm|llms|nlp|computer vision|"
    r"research scientist|applied scientist|mlops|reinforcement learning|"
    r"foundation model|generative ai|genai|research engineer|agentic)\b",
    re.I,
)
_SECURITY_RE = re.compile(
    r"\b(security|infosec|appsec|secops|devsecops|trust\s*&\s*safety|"
    r"cryptography|red team|threat|cyber|soc\s?2|grc|compliance|privacy|"
    r"ciso|iam|vulnerability)\b",
    re.I,
)
_DATA_INFRA_RE = re.compile(
    r"\b(data scientist|data engineer|analytics engineer|platform engineer|"
    r"site reliability|\bsre\b|devops|infrastructure|cloud engineer|"
    r"database|mlops|kubernetes)\b",
    re.I,
)
_ENTERPRISE_SALES_RE = re.compile(
    r"\b(enterprise\s+ae|enterprise\s+account|account executive|"
    r"solutions engineer|sales engineer|revops|revenue operations|"
    r"deal desk|strategic account|enterprise sales|gtm|partnerships|"
    r"commercial ae|cro)\b",
    re.I,
)
_ENGINEERING_RE = re.compile(
    r"\b(engineer|developer|architect|sre|devops|infrastructure|platform|"
    r"backend|frontend|full[- ]?stack|ios|android|mobile|embedded|firmware|"
    r"systems|qa|software|tech lead|cto)\b",
    re.I,
)
_EXECUTIVE_RE = re.compile(
    r"\b(chief|ceo|cto|cfo|coo|cmo|cro|cpo|ciso|general counsel|president|"
    r"co-founder)\b",
    re.I,
)
_DIRECTOR_VP_RE = re.compile(
    r"\b(vp|vice president|svp|evp|director|head of)\b",
    re.I,
)
_MANAGER_RE = re.compile(
    r"\b(manager|engineering manager|team lead|group lead)\b",
    re.I,
)
_STAFF_RE = re.compile(
    r"\b(staff|principal|distinguished|fellow|architect|lead\b)\b",
    re.I,
)
_SENIOR_RE = re.compile(r"\b(senior|sr\.?|iii|iv|l5|l6)\b", re.I)
_INTERN_RE = re.compile(r"\b(intern|internship|co-op|apprentice)\b", re.I)
_JUNIOR_RE = re.compile(r"\b(junior|jr\.?|entry|associate|new grad|graduate)\b", re.I)

_TECH_PATTERNS: List[Tuple[str, re.Pattern[str]]] = [
    ("TypeScript", re.compile(r"\btypescript\b", re.I)),
    ("Python", re.compile(r"\bpython\b", re.I)),
    ("Rust", re.compile(r"\brust\b", re.I)),
    ("Go", re.compile(r"\b(golang|go\s+engineer|go\s+developer)\b", re.I)),
    ("React", re.compile(r"\breact(?:\.js|js)?\b", re.I)),
    ("Next.js", re.compile(r"\bnext\.?js\b", re.I)),
    ("Node.js", re.compile(r"\bnode\.?js\b", re.I)),
    ("Kubernetes", re.compile(r"\b(kubernetes|k8s)\b", re.I)),
    ("Docker", re.compile(r"\bdocker\b", re.I)),
    ("Terraform", re.compile(r"\bterraform\b", re.I)),
    ("AWS", re.compile(r"\b(aws|amazon web services)\b", re.I)),
    ("GCP", re.compile(r"\b(gcp|google cloud)\b", re.I)),
    ("Azure", re.compile(r"\bazure\b", re.I)),
    ("PostgreSQL", re.compile(r"\b(postgres|postgresql)\b", re.I)),
    ("ClickHouse", re.compile(r"\bclickhouse\b", re.I)),
    ("Snowflake", re.compile(r"\bsnowflake\b", re.I)),
    ("Databricks", re.compile(r"\bdatabricks\b", re.I)),
    ("Kafka", re.compile(r"\bkafka\b", re.I)),
    ("PyTorch", re.compile(r"\bpytorch\b", re.I)),
    ("TensorFlow", re.compile(r"\btensorflow\b", re.I)),
    ("CUDA", re.compile(r"\bcuda\b", re.I)),
    ("LLM / GenAI", re.compile(r"\b(llm|llms|large language model|generative ai|genai|agentic)\b", re.I)),
    ("RAG", re.compile(r"\brag\b", re.I)),
    ("MCP", re.compile(r"\b(model context protocol|\bmcp\b)\b", re.I)),
    ("LangChain", re.compile(r"\blangchain\b", re.I)),
    ("SOC 2", re.compile(r"\bsoc\s?2\b", re.I)),
    ("Salesforce", re.compile(r"\bsalesforce\b", re.I)),
    ("HubSpot", re.compile(r"\bhubspot\b", re.I)),
]

_COUNTRY_PATTERNS: List[Tuple[re.Pattern[str], str]] = [
    (
        re.compile(
            r"\b(united states|u\.s\.a?\.?|usa|san francisco|new york|nyc|"
            r"seattle|austin|boston|chicago|los angeles|washington,?\s*dc|"
            r"denver|california|texas|massachusetts)\b|,\s*(ca|ny|wa|tx|ma|co)\b",
            re.I,
        ),
        "United States",
    ),
    (re.compile(r"\b(united kingdom|uk\b|london|manchester|edinburgh)\b", re.I), "United Kingdom"),
    (re.compile(r"\b(canada|toronto|vancouver|montreal|ottawa)\b", re.I), "Canada"),
    (re.compile(r"\b(germany|berlin|munich|frankfurt|hamburg)\b", re.I), "Germany"),
    (re.compile(r"\b(france|paris|lyon)\b", re.I), "France"),
    (re.compile(r"\b(ireland|dublin)\b", re.I), "Ireland"),
    (re.compile(r"\b(netherlands|amsterdam|rotterdam)\b", re.I), "Netherlands"),
    (re.compile(r"\b(spain|madrid|barcelona)\b", re.I), "Spain"),
    (re.compile(r"\b(switzerland|zurich|geneva)\b", re.I), "Switzerland"),
    (re.compile(r"\b(sweden|stockholm)\b", re.I), "Sweden"),
    (re.compile(r"\b(poland|warsaw|krakow)\b", re.I), "Poland"),
    (re.compile(r"\b(singapore)\b", re.I), "Singapore"),
    (re.compile(r"\b(japan|tokyo)\b", re.I), "Japan"),
    (re.compile(r"\b(india|bengaluru|bangalore|mumbai|hyderabad)\b", re.I), "India"),
    (re.compile(r"\b(australia|sydney|melbourne)\b", re.I), "Australia"),
    (re.compile(r"\b(brazil|sao paulo|são paulo)\b", re.I), "Brazil"),
    (re.compile(r"\b(europe|emea|eu\b)\b", re.I), "Europe"),
]

_SALARY_RE = re.compile(
    r"(?:(USD|EUR|GBP|CAD|AUD|CHF)\s*)?([$€£])\s*"
    r"([0-9]{2,3}(?:,[0-9]{3})+|[0-9]{2,3}(?:\.[0-9]+)?\s*[kK])\s*"
    r"(?:-|–|—|to)\s*(?:[$€£])?\s*"
    r"([0-9]{2,3}(?:,[0-9]{3})+|[0-9]{2,3}(?:\.[0-9]+)?\s*[kK])"
    r"(?:\s*(USD|EUR|GBP|CAD|AUD|CHF))?",
    re.I,
)


RULE_DEFINITIONS: Dict[str, Dict[str, Any]] = {
    "ATS001": {
        "id": "ATS001",
        "name": "CompetitorHiringSurge",
        "shortDescription": "Competitor hiring surge or rapid department headcount expansion detected",
        "fullDescription": (
            "Flags companies experiencing an active hiring surge (high hiring velocity score, "
            "7-day burst of new postings, or >=25% / >=3-role expansion compared to baseline)."
        ),
        "help": (
            "Review newly opened departments and roles to anticipate competitor product launches, "
            "market pushes, or high-intent B2B buying windows."
        ),
        "defaultLevel": "warning",
        "tags": ["hiring-signals", "velocity", "competitor-intel"],
    },
    "ATS002": {
        "id": "ATS002",
        "name": "LeadershipExecutiveHire",
        "shortDescription": "VP, Director, or C-suite leadership hire detected",
        "fullDescription": (
            "Flags openings for executive or VP/Director-level leadership (CTO, CISO, CRO, VP Engineering, "
            "Head of AI, Director of Sales), often preceding budget shifts or strategic re-platforming."
        ),
        "help": (
            "Executive hires typically bring new tooling budgets and strategic initiatives within 60-90 days."
        ),
        "defaultLevel": "warning",
        "tags": ["hiring-signals", "leadership", "executive"],
    },
    "ATS003": {
        "id": "ATS003",
        "name": "AiSecurityStackSignal",
        "shortDescription": "AI/ML, Security/Compliance, or watched tech-stack hiring signal detected",
        "fullDescription": (
            "Flags companies actively hiring for AI/ML engineering, AppSec/SOC 2/GRC security roles, "
            "or user-specified watched stack keywords."
        ),
        "help": (
            "Use extracted AI, security, and infrastructure stack tags to route specialized sales plays "
            "or track competitor technology investments."
        ),
        "defaultLevel": "note",
        "tags": ["hiring-signals", "ai-ml", "security", "tech-stack"],
    },
    "ATS004": {
        "id": "ATS004",
        "name": "GeographyRemoteExpansion",
        "shortDescription": "New geography launch or remote-work expansion detected",
        "fullDescription": (
            "Flags newly opened hiring geographies compared to a saved baseline, a >=15 percentage-point "
            "jump in remote role share, or multi-region/remote-first hiring footprints."
        ),
        "help": (
            "New country hiring hubs or remote-policy shifts frequently signal international GTM expansion."
        ),
        "defaultLevel": "note",
        "tags": ["hiring-signals", "geography", "remote-work"],
    },
}


@dataclass
class SignalFinding:
    """A single structured hiring-intent rule alert."""

    ruleId: str
    ruleName: str
    severity: str  # "warning" | "note" | "error"
    companyName: str
    companySlug: str
    ats: str
    message: str
    artifactUri: str = "ats-hiring-signals-report.json"
    line: int = 1
    evidence: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (value or "").strip().lower()).strip("-")
    return slug or "unknown"


def _parse_salary_number(raw: str) -> int:
    cleaned = raw.replace(",", "").strip().lower()
    if cleaned.endswith("k"):
        return round(float(cleaned[:-1]) * 1000)
    return round(float(cleaned))


def extract_salary(text: Optional[str]) -> Tuple[Optional[int], Optional[int], Optional[str], Optional[str]]:
    if not text:
        return None, None, None, None
    match = _SALARY_RE.search(text)
    if not match:
        return None, None, None, None
    lo = _parse_salary_number(match.group(3))
    hi = _parse_salary_number(match.group(4))
    if not (25_000 <= lo <= hi <= 2_000_000):
        return None, None, None, None
    sym = match.group(2)
    currency = (match.group(1) or match.group(5) or "").upper()
    if not currency:
        currency = "EUR" if sym == "€" else ("GBP" if sym == "£" else "USD")
    return lo, hi, currency, re.sub(r"\s+", " ", match.group(0)).strip()


def classify_role_category(title: str, department: str = "") -> str:
    blob = f"{title} {department}".lower()
    if _AI_ROLE_RE.search(blob):
        return "ai_ml"
    if _SECURITY_RE.search(blob):
        return "security"
    if _DATA_INFRA_RE.search(blob):
        return "data"
    if _ENGINEERING_RE.search(blob):
        return "engineering"
    if _ENTERPRISE_SALES_RE.search(blob):
        return "sales_gtm"
    if re.search(r"\b(product manager|product lead|head of product|cpo|tpm)\b", blob):
        return "product"
    if re.search(r"\b(designer|ux|ui|product design|design systems)\b", blob):
        return "design"
    if re.search(r"\b(marketing|growth|demand gen|devrel|product marketing)\b", blob):
        return "marketing"
    if re.search(r"\b(finance|accounting|legal|counsel|audit|cfo)\b", blob):
        return "finance_legal"
    if re.search(r"\b(operations|chief of staff|strategy|bizops|revops)\b", blob):
        return "operations"
    return "other"


def classify_seniority(title: str) -> str:
    s = (title or "").lower()
    if _INTERN_RE.search(s):
        return "intern"
    if _EXECUTIVE_RE.search(s):
        return "executive"
    if _DIRECTOR_VP_RE.search(s):
        return "director_vp"
    if _MANAGER_RE.search(s):
        return "manager"
    if _STAFF_RE.search(s):
        return "staff_principal"
    if _SENIOR_RE.search(s):
        return "senior"
    if _JUNIOR_RE.search(s):
        return "junior"
    return "mid"


def infer_workplace(job: Dict[str, Any]) -> Tuple[bool, str]:
    raw_wp = str(job.get("workplaceType") or job.get("workplace") or "").lower().strip()
    explicit_remote = job.get("isRemote")
    loc = str(job.get("location") or "")
    title = str(job.get("title") or "")
    blob = f"{loc} {title}".lower()

    if raw_wp == "remote" or explicit_remote is True:
        return True, "remote"
    if raw_wp == "hybrid":
        return False, "hybrid"
    if raw_wp in {"onsite", "on-site", "on_site", "in-office"}:
        return False, "onsite"
    if re.search(r"\b(remote|work from home|distributed|anywhere)\b", blob):
        if re.search(r"\bhybrid\b", blob):
            return False, "hybrid"
        return True, "remote"
    if re.search(r"\bhybrid\b", blob):
        return False, "hybrid"
    if loc.strip():
        return False, "onsite"
    return False, "unspecified"


def infer_country(location: str, explicit_country: Optional[str] = None) -> str:
    if explicit_country and str(explicit_country).strip():
        return str(explicit_country).strip()
    for pat, country in _COUNTRY_PATTERNS:
        if pat.search(location or ""):
            return country
    if re.search(r"\b(remote|global|worldwide|distributed|anywhere)\b", location or "", re.I):
        return "Global / Remote"
    return "Other" if (location or "").strip() else "Unspecified"


def extract_tech_stack(text: str) -> List[str]:
    if not text:
        return []
    return [label for label, pat in _TECH_PATTERNS if pat.search(text)]


def _calc_days_since(iso_date: Optional[str], reference_now: Optional[datetime] = None) -> Optional[int]:
    if not iso_date:
        return None
    try:
        cleaned = iso_date.strip().replace("Z", "+00:00")
        dt = datetime.fromisoformat(cleaned)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        now = reference_now or datetime.now(timezone.utc)
        delta = (now - dt).days
        return max(0, delta)
    except ValueError:
        return None


def normalize_job(raw: Dict[str, Any], *, reference_now: Optional[datetime] = None) -> Dict[str, Any]:
    """Normalize an Apify dataset item or arbitrary ATS job JSON record."""
    company_name = str(raw.get("companyName") or raw.get("company") or raw.get("organization") or "Unknown Company").strip()
    company_slug = str(raw.get("companySlug") or _slugify(company_name)).strip()
    ats = str(raw.get("ats") or raw.get("source") or raw.get("platform") or "custom").strip().lower()
    title = str(raw.get("title") or raw.get("jobTitle") or "Untitled Role").strip()
    department = str(raw.get("department") or raw.get("team") or "General").strip()
    team = str(raw.get("team") or "").strip()
    location = str(raw.get("location") or "").strip()
    locations = raw.get("locations") if isinstance(raw.get("locations"), list) else ([location] if location else [])
    country = infer_country(location, raw.get("country"))
    is_remote, workplace_type = infer_workplace(raw)

    role_category = str(raw.get("roleCategory") or "").strip().lower() or classify_role_category(title, department)
    seniority = str(raw.get("seniority") or "").strip().lower() or classify_seniority(title)

    desc = str(raw.get("descriptionPlain") or raw.get("description") or "")
    existing_stack = raw.get("techStack")
    if isinstance(existing_stack, list) and existing_stack:
        tech_stack = [str(item).strip() for item in existing_stack if str(item).strip()]
    else:
        tech_stack = extract_tech_stack(f"{title} {department} {team} {desc}")

    sal_min = raw.get("salaryMin")
    sal_max = raw.get("salaryMax")
    sal_cur = raw.get("salaryCurrency")
    sal_text = raw.get("salaryText")
    if sal_min is None and sal_max is None:
        p_min, p_max, p_cur, p_text = extract_salary(f"{sal_text or ''} {desc}")
        sal_min, sal_max, sal_cur = p_min, p_max, p_cur
        sal_text = sal_text or p_text

    days_since = raw.get("daysSincePosted")
    if days_since is None:
        days_since = _calc_days_since(raw.get("publishedAt") or raw.get("updatedAt"), reference_now=reference_now)
    elif isinstance(days_since, (int, float)):
        days_since = max(0, int(days_since))
    else:
        days_since = None

    job_id = str(raw.get("jobId") or raw.get("id") or _slugify(f"{title}-{location}")[:40])
    job_uid = str(raw.get("jobUid") or f"{ats}:{company_slug}:{job_id}")

    return {
        "jobUid": job_uid,
        "ats": ats,
        "companySlug": company_slug,
        "companyName": company_name,
        "boardUrl": str(raw.get("boardUrl") or raw.get("jobUrl") or raw.get("url") or ""),
        "jobId": job_id,
        "title": title,
        "department": department,
        "team": team,
        "roleCategory": role_category,
        "seniority": seniority,
        "location": location or ("Remote" if is_remote else "Unspecified"),
        "locations": [str(x) for x in locations],
        "country": country,
        "isRemote": bool(is_remote),
        "workplaceType": workplace_type,
        "salaryMin": sal_min,
        "salaryMax": sal_max,
        "salaryCurrency": sal_cur,
        "salaryText": sal_text,
        "techStack": tech_stack,
        "publishedAt": raw.get("publishedAt"),
        "daysSincePosted": days_since,
        "jobUrl": str(raw.get("jobUrl") or raw.get("url") or ""),
        "descriptionPlain": desc or None,
    }


def parse_input_payload(payload: Any) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Parse flexible JSON inputs into `(normalized_jobs, precomputed_signals)`.
    Supports:
      - list[job] (Apify dataset export or custom jobs array)
      - {"jobs": [...]} (Standby /api/jobs export)
      - {"companies": [...], "jobs": [...]} (prior ats-hiring-signals report)
      - {"signals": [...]} (Standby /api/signals export)
    """
    if isinstance(payload, list):
        return [normalize_job(item) for item in payload if isinstance(item, dict)], []
    if isinstance(payload, dict):
        if isinstance(payload.get("jobs"), list) and payload["jobs"]:
            return [normalize_job(item) for item in payload["jobs"] if isinstance(item, dict)], []
        if isinstance(payload.get("signals"), list):
            return [], [dict(s) for s in payload["signals"] if isinstance(s, dict)]
        if isinstance(payload.get("companies"), list):
            return [], [dict(c) for c in payload["companies"] if isinstance(c, dict)]
        if isinstance(payload.get("items"), list):
            return [normalize_job(item) for item in payload["items"] if isinstance(item, dict)], []
    raise ValueError(
        "Unsupported JSON input shape. Expected a JSON array of job objects, "
        '{"jobs": [...]}, {"signals": [...]}, or a prior ats-hiring-signals report.'
    )


def _compute_company_signal(
    jobs: Sequence[Dict[str, Any]],
    *,
    watch_keywords: Sequence[str] = (),
) -> Dict[str, Any]:
    first = jobs[0]
    company_name = first["companyName"]
    company_slug = first["companySlug"]
    ats = first["ats"]
    board_url = first.get("boardUrl", "")
    total = len(jobs)

    posted7 = 0
    posted30 = 0
    remote_count = 0
    hybrid_count = 0
    onsite_count = 0
    ai_roles = 0
    sales_roles = 0
    sec_roles = 0
    data_roles = 0
    exec_roles: List[str] = []
    usd_midpoints: List[int] = []
    dept_counts: Counter[str] = Counter()
    cat_counts: Counter[str] = Counter()
    tech_counts: Counter[str] = Counter()
    country_counts: Counter[str] = Counter()
    matched_kw_counts: Counter[str] = Counter()

    lower_watch = [kw.strip() for kw in watch_keywords if kw.strip()]

    for j in jobs:
        days = j.get("daysSincePosted")
        if days is not None:
            if days <= 7:
                posted7 += 1
            if days <= 30:
                posted30 += 1

        wp = j.get("workplaceType", "unspecified")
        if j.get("isRemote") or wp == "remote":
            remote_count += 1
        elif wp == "hybrid":
            hybrid_count += 1
        else:
            onsite_count += 1

        role_blob = f"{j.get('title', '')} {j.get('department', '')} {j.get('team', '')}"
        full_blob = f"{role_blob} {' '.join(j.get('techStack', []))} {j.get('descriptionPlain') or ''}".lower()

        is_tech_cat = j.get("roleCategory") in {"ai_ml", "engineering", "data", "product"}
        if (
            j.get("roleCategory") == "ai_ml"
            or _AI_ROLE_RE.search(role_blob)
            or (is_tech_cat and any(t in {"PyTorch", "TensorFlow", "CUDA", "RAG", "MCP", "LangChain"} for t in j.get("techStack", [])))
        ):
            ai_roles += 1
        if _ENTERPRISE_SALES_RE.search(role_blob):
            sales_roles += 1
        if j.get("roleCategory") == "security" or _SECURITY_RE.search(role_blob):
            sec_roles += 1
        if j.get("roleCategory") == "data" or _DATA_INFRA_RE.search(role_blob):
            data_roles += 1
        if j.get("seniority") in {"executive", "director_vp"}:
            exec_roles.append(j["title"])

        if j.get("salaryCurrency") == "USD" and j.get("salaryMin") and j.get("salaryMax"):
            usd_midpoints.append(round((float(j["salaryMin"]) + float(j["salaryMax"])) / 2))

        dept_counts[j.get("department") or "General"] += 1
        cat_counts[j.get("roleCategory") or "other"] += 1
        for tech in j.get("techStack", []):
            tech_counts[tech] += 1
        loc_key = j.get("country") if j.get("country") not in {None, "", "Other", "Unspecified"} else (j.get("location") or "Unspecified")
        country_counts[loc_key] += 1

        for kw in lower_watch:
            if kw.lower() in full_blob:
                matched_kw_counts[kw] += 1

    usd_midpoints.sort()
    median_salary = usd_midpoints[len(usd_midpoints) // 2] if usd_midpoints else None

    vol_pts = min(40, round((math.log10(total + 1) / math.log10(301)) * 40)) if total > 0 else 0
    fresh30_pts = min(35, round((math.log10(posted30 + 1) / math.log10(81)) * 35)) if posted30 > 0 else 0
    burst7_pts = min(25, round((math.log10(posted7 + 1) / math.log10(26)) * 25)) if posted7 > 0 else 0
    velocity = min(100, vol_pts + fresh30_pts + burst7_pts)
    hiring_surge = velocity >= 65 or posted7 >= 8 or (total >= 6 and posted7 >= 4) or (total >= 20 and posted30 / max(1, total) >= 0.35)

    remote_pct = round((remote_count / total) * 100) if total else 0
    ai_pct = round((ai_roles / total) * 100) if total else 0

    is_ai = ai_roles >= 1
    is_sales = sales_roles >= 2 or (total <= 15 and sales_roles >= 1)
    is_sec = sec_roles >= 1
    is_data = data_roles >= 1
    is_exec = len(exec_roles) >= 1

    triggers: List[str] = []
    if is_ai:
        triggers.append(f"AI/ML ({ai_roles} roles, {ai_pct}%)")
    if is_sales:
        triggers.append(f"Enterprise Sales/GTM ({sales_roles})")
    if is_sec:
        triggers.append(f"Security/Compliance ({sec_roles})")
    if is_data:
        triggers.append(f"Data/Infra ({data_roles})")
    if is_exec:
        triggers.append(f"VP/Exec Leadership ({len(exec_roles)})")
    salary_note = f"; median USD salary ${median_salary:,}" if median_salary else ""
    summary = (
        f"{company_name} active B2B triggers: {' | '.join(triggers)}; {remote_pct}% remote{salary_note}."
        if triggers
        else f"{company_name}: steady hiring ({total} open roles, {remote_pct}% remote{salary_note})."
    )

    return {
        "companyName": company_name,
        "companySlug": company_slug,
        "ats": ats,
        "boardUrl": board_url,
        "totalOpenRoles": total,
        "postedLast7Days": posted7,
        "postedLast30Days": posted30,
        "hiringVelocityScore": velocity,
        "hiringSurge": hiring_surge,
        "isHiringAI": is_ai,
        "aiRolesCount": ai_roles,
        "aiRolesPct": ai_pct,
        "isScalingEnterpriseSales": is_sales,
        "enterpriseSalesRolesCount": sales_roles,
        "isHiringSecurityCompliance": is_sec,
        "securityRolesCount": sec_roles,
        "isHiringDataInfra": is_data,
        "dataInfraRolesCount": data_roles,
        "isHiringExecutiveLeadership": is_exec,
        "executiveRolesCount": len(exec_roles),
        "executiveRoles": sorted(set(exec_roles)),
        "remoteRolesCount": remote_count,
        "hybridRolesCount": hybrid_count,
        "onsiteRolesCount": onsite_count,
        "remoteRatioPct": remote_pct,
        "medianSalaryUsd": median_salary,
        "departmentCounts": dict(dept_counts.most_common()),
        "topHiringDepartments": [
            {"department": d, "count": c, "share": round(c / total, 2) if total else 0.0}
            for d, c in dept_counts.most_common(6)
        ],
        "topRoleCategories": [
            {"category": cat, "count": c, "share": round(c / total, 2) if total else 0.0}
            for cat, c in cat_counts.most_common(6)
        ],
        "topTechStack": [{"tech": t, "count": c} for t, c in tech_counts.most_common(10)],
        "countries": [loc for loc, _ in country_counts.most_common()],
        "countryCounts": dict(country_counts.most_common()),
        "matchedKeywords": [{"keyword": k, "count": c} for k, c in matched_kw_counts.most_common()],
        "buyingIntentSummary": summary,
    }


def _find_company_line_numbers(input_path: Optional[str], company_slugs: Iterable[str]) -> Dict[str, int]:
    """Best-effort 1-indexed line lookup in a JSON input file for precise SARIF locations."""
    if not input_path:
        return {}
    p = Path(input_path)
    if not p.is_file():
        return {}
    try:
        lines = p.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return {}
    slug_set = {s.lower() for s in company_slugs}
    found: Dict[str, int] = {}
    for idx, line in enumerate(lines, start=1):
        low = line.lower()
        for slug in list(slug_set):
            if slug in low and slug not in found:
                found[slug] = idx
    return found


def _normalize_precomputed_signal(sig: Dict[str, Any], watch_keywords: Sequence[str] = ()) -> Dict[str, Any]:
    """Ensure a precomputed Standby /api/signals record has consistent fields."""
    out = dict(sig)
    out.setdefault("companyName", out.get("companySlug", "Unknown"))
    out.setdefault("companySlug", _slugify(str(out["companyName"])))
    out.setdefault("ats", "unknown")
    out.setdefault("boardUrl", "")
    total = int(out.get("totalOpenRoles") or 0)
    out["totalOpenRoles"] = total
    out.setdefault("postedLast7Days", 0)
    out.setdefault("postedLast30Days", 0)
    out.setdefault("hiringVelocityScore", 0)
    out.setdefault("hiringSurge", False)
    out.setdefault("isHiringAI", int(out.get("aiRolesCount") or 0) > 0)
    out.setdefault("aiRolesCount", 0)
    out.setdefault("aiRolesPct", round(int(out["aiRolesCount"]) / total * 100) if total else 0)
    out.setdefault("isScalingEnterpriseSales", int(out.get("enterpriseSalesRolesCount") or 0) > 0)
    out.setdefault("enterpriseSalesRolesCount", 0)
    out.setdefault("isHiringSecurityCompliance", int(out.get("securityRolesCount") or 0) > 0)
    out.setdefault("securityRolesCount", 0)
    out.setdefault("isHiringDataInfra", int(out.get("dataInfraRolesCount") or 0) > 0)
    out.setdefault("dataInfraRolesCount", 0)
    out.setdefault("isHiringExecutiveLeadership", int(out.get("executiveRolesCount") or 0) > 0)
    out.setdefault("executiveRolesCount", 0)
    out.setdefault("executiveRoles", [])
    remote_pct = int(out.get("remoteRatioPct") or 0)
    out["remoteRatioPct"] = remote_pct
    out.setdefault("remoteRolesCount", round(total * remote_pct / 100))
    out.setdefault("hybridRolesCount", 0)
    out.setdefault("onsiteRolesCount", max(0, total - int(out["remoteRolesCount"])))
    out.setdefault("departmentCounts", {
        d["department"]: d["count"]
        for d in (out.get("topHiringDepartments") or out.get("topDepartments") or [])
        if isinstance(d, dict) and "department" in d
    })
    if "countries" not in out:
        top_locs = out.get("topLocations") or []
        out["countries"] = [
            loc["location"] for loc in top_locs if isinstance(loc, dict) and loc.get("location")
        ]
    out.setdefault("topTechStack", [])
    out.setdefault("matchedKeywords", [])
    if watch_keywords and not out["matchedKeywords"]:
        stack_blob = " ".join(
            f"{t.get('tech', '')}" if isinstance(t, dict) else str(t) for t in out["topTechStack"]
        )
        blob = f"{stack_blob} {out.get('buyingIntentSummary', '')}".lower()
        out["matchedKeywords"] = [
            {"keyword": kw.strip(), "count": 1}
            for kw in watch_keywords
            if kw.strip() and kw.strip().lower() in blob
        ]
    return out


def compute_baseline_diff(
    current_companies: Sequence[Dict[str, Any]],
    current_jobs: Sequence[Dict[str, Any]],
    baseline_companies: Sequence[Dict[str, Any]],
    baseline_jobs: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    """Diff current hiring snapshot against a baseline snapshot."""
    prev_by_slug = {c["companySlug"]: c for c in baseline_companies}
    prev_job_keys = {
        (j["companySlug"], j["title"].lower(), j.get("location", "").lower())
        for j in baseline_jobs
    }
    curr_job_keys = {
        (j["companySlug"], j["title"].lower(), j.get("location", "").lower())
        for j in current_jobs
    }

    per_company: Dict[str, Dict[str, Any]] = {}
    total_role_delta = 0
    new_companies: List[str] = []

    for curr in current_companies:
        slug = curr["companySlug"]
        prev = prev_by_slug.get(slug)
        prev_roles = int(prev.get("totalOpenRoles", 0)) if prev else 0
        curr_roles = int(curr.get("totalOpenRoles", 0))
        role_delta = curr_roles - prev_roles
        total_role_delta += role_delta
        growth_pct = round((role_delta / prev_roles) * 100, 1) if prev_roles > 0 else (100.0 if curr_roles > 0 else 0.0)
        if prev is None:
            new_companies.append(curr["companyName"])

        prev_depts = (prev or {}).get("departmentCounts") or {}
        curr_depts = curr.get("departmentCounts") or {}
        dept_deltas: Dict[str, int] = {}
        for dept in set(curr_depts) | set(prev_depts):
            delta = int(curr_depts.get(dept, 0)) - int(prev_depts.get(dept, 0))
            if delta != 0:
                dept_deltas[dept] = delta

        prev_countries = {c for c in ((prev or {}).get("countries") or []) if c not in {"Unspecified", "Other"}}
        curr_countries = {c for c in (curr.get("countries") or []) if c not in {"Unspecified", "Other"}}
        new_geos = sorted(curr_countries - prev_countries) if prev is not None else []

        prev_remote_pct = int((prev or {}).get("remoteRatioPct") or 0)
        remote_delta_pp = int(curr.get("remoteRatioPct") or 0) - prev_remote_pct if prev is not None else 0

        prev_exec_titles = {t.lower() for t in ((prev or {}).get("executiveRoles") or [])}
        new_exec_roles = [
            t for t in (curr.get("executiveRoles") or []) if t.lower() not in prev_exec_titles
        ] if prev is not None else list(curr.get("executiveRoles") or [])

        per_company[slug] = {
            "companyName": curr["companyName"],
            "isNewCompany": prev is None,
            "previousOpenRoles": prev_roles,
            "currentOpenRoles": curr_roles,
            "roleDelta": role_delta,
            "roleGrowthPct": growth_pct,
            "departmentDeltas": dept_deltas,
            "newGeographies": new_geos,
            "remoteRatioDeltaPp": remote_delta_pp,
            "newExecutiveRoles": new_exec_roles,
        }

    new_jobs_list = [
        {"companyName": j["companyName"], "title": j["title"], "department": j["department"], "location": j["location"]}
        for j in current_jobs
        if (j["companySlug"], j["title"].lower(), j.get("location", "").lower()) not in prev_job_keys
    ]
    closed_jobs_count = len(prev_job_keys - curr_job_keys) if baseline_jobs else 0

    return {
        "totalRoleDelta": total_role_delta,
        "newCompanies": new_companies,
        "newRolesCount": len(new_jobs_list),
        "closedRolesCount": closed_jobs_count,
        "newRolesSample": new_jobs_list[:20],
        "perCompany": per_company,
    }


def evaluate_signal_findings(
    companies: Sequence[Dict[str, Any]],
    *,
    diff: Optional[Dict[str, Any]] = None,
    artifact_uri: str = "ats-hiring-signals-report.json",
    line_map: Optional[Dict[str, int]] = None,
) -> List[SignalFinding]:
    """Evaluate ATS001-ATS004 hiring-intent rules across analyzed companies."""
    findings: List[SignalFinding] = []
    lmap = line_map or {}
    per_co_diff = (diff or {}).get("perCompany", {})

    for co in companies:
        slug = co["companySlug"]
        name = co["companyName"]
        ats = co.get("ats", "unknown")
        line = lmap.get(slug.lower(), 1)
        cdiff = per_co_diff.get(slug)

        # ATS001: Competitor Hiring Surge
        role_delta = int(cdiff["roleDelta"]) if cdiff else 0
        growth_pct = float(cdiff["roleGrowthPct"]) if cdiff else 0.0
        surging_depts = [
            f"{d} (+{delta})"
            for d, delta in sorted(((cdiff or {}).get("departmentDeltas") or {}).items(), key=lambda kv: -kv[1])
            if delta >= 2
        ]
        baseline_surge = bool(
            cdiff
            and not cdiff.get("isNewCompany")
            and (role_delta >= 3 or (growth_pct >= 25.0 and co["totalOpenRoles"] >= 3) or bool(surging_depts))
        )
        if co.get("hiringSurge") or baseline_surge:
            parts = [
                f"{name} ({ats}) hiring surge: {co['totalOpenRoles']} open roles",
                f"velocity {co['hiringVelocityScore']}/100",
                f"{co['postedLast7Days']} posted in 7d",
            ]
            if cdiff and not cdiff.get("isNewCompany"):
                sign = "+" if role_delta >= 0 else ""
                parts.append(f"delta {sign}{role_delta} ({sign}{growth_pct:.0f}% vs baseline)")
            if surging_depts:
                parts.append(f"department surges: {', '.join(surging_depts[:3])}")
            findings.append(
                SignalFinding(
                    ruleId="ATS001",
                    ruleName=RULE_DEFINITIONS["ATS001"]["name"],
                    severity="warning",
                    companyName=name,
                    companySlug=slug,
                    ats=ats,
                    message=" | ".join(parts),
                    artifactUri=artifact_uri,
                    line=line,
                    evidence={
                        "totalOpenRoles": co["totalOpenRoles"],
                        "hiringVelocityScore": co["hiringVelocityScore"],
                        "postedLast7Days": co["postedLast7Days"],
                        "roleDelta": role_delta,
                        "surgingDepartments": surging_depts,
                    },
                )
            )

        # ATS002: Leadership / VP Signal
        exec_count = int(co.get("executiveRolesCount") or 0)
        new_execs = (cdiff or {}).get("newExecutiveRoles") or []
        if exec_count >= 1:
            exec_list = new_execs if (cdiff and new_execs) else (co.get("executiveRoles") or [])
            titles_str = ", ".join(exec_list[:3]) if exec_list else f"{exec_count} leadership role(s)"
            prefix = "New leadership hire(s) vs baseline" if (cdiff and new_execs) else "Executive / VP hiring signal"
            findings.append(
                SignalFinding(
                    ruleId="ATS002",
                    ruleName=RULE_DEFINITIONS["ATS002"]["name"],
                    severity="warning",
                    companyName=name,
                    companySlug=slug,
                    ats=ats,
                    message=f"{name} ({ats}) {prefix}: {titles_str} ({exec_count} total VP/Exec roles).",
                    artifactUri=artifact_uri,
                    line=line,
                    evidence={
                        "executiveRolesCount": exec_count,
                        "executiveRoles": exec_list[:5],
                    },
                )
            )

        # ATS003: AI / Security Stack Signal (or watched custom keywords)
        ai_count = int(co.get("aiRolesCount") or 0)
        sec_count = int(co.get("securityRolesCount") or 0)
        matched_kws = co.get("matchedKeywords") or []
        if ai_count >= 1 or sec_count >= 1 or matched_kws:
            seg: List[str] = []
            if ai_count >= 1:
                ai_word = "role" if ai_count == 1 else "roles"
                seg.append(f"AI/ML ({ai_count} {ai_word}, {co.get('aiRolesPct', 0)}%)")
            if sec_count >= 1:
                sec_word = "role" if sec_count == 1 else "roles"
                seg.append(f"Security/Compliance ({sec_count} {sec_word})")
            if matched_kws:
                kw_str = ", ".join(f"{k['keyword']} ({k['count']})" for k in matched_kws[:5])
                seg.append(f"Watched keywords: {kw_str}")
            top_stack = [
                t["tech"] if isinstance(t, dict) else str(t)
                for t in (co.get("topTechStack") or [])[:5]
            ]
            if top_stack:
                seg.append(f"Stack: {', '.join(top_stack)}")
            severity = "warning" if (ai_count >= 2 and sec_count >= 1) else "note"
            findings.append(
                SignalFinding(
                    ruleId="ATS003",
                    ruleName=RULE_DEFINITIONS["ATS003"]["name"],
                    severity=severity,
                    companyName=name,
                    companySlug=slug,
                    ats=ats,
                    message=f"{name} ({ats}) tech/stack intent: {' | '.join(seg)}.",
                    artifactUri=artifact_uri,
                    line=line,
                    evidence={
                        "aiRolesCount": ai_count,
                        "securityRolesCount": sec_count,
                        "matchedKeywords": matched_kws,
                        "topTechStack": top_stack,
                    },
                )
            )

        # ATS004: New Geography / Remote Expansion
        new_geos = (cdiff or {}).get("newGeographies") or []
        remote_delta = int((cdiff or {}).get("remoteRatioDeltaPp") or 0)
        countries = [c for c in (co.get("countries") or []) if c not in {"Unspecified", "Other"}]
        remote_pct = int(co.get("remoteRatioPct") or 0)
        remote_roles = int(co.get("remoteRolesCount") or 0)
        geo_reasons: List[str] = []
        if new_geos:
            geo_reasons.append(f"new geographies vs baseline: {', '.join(new_geos)}")
        if remote_delta >= 15:
            geo_reasons.append(f"remote share jumped +{remote_delta}pp to {remote_pct}%")
        if not cdiff:
            if len(countries) >= 3:
                geo_reasons.append(f"multi-region hiring across {len(countries)} geographies ({', '.join(countries[:4])})")
            if remote_pct >= 50 and remote_roles >= 2:
                geo_reasons.append(f"remote-first expansion ({remote_pct}% remote, {remote_roles}/{co['totalOpenRoles']} roles)")
        if geo_reasons:
            findings.append(
                SignalFinding(
                    ruleId="ATS004",
                    ruleName=RULE_DEFINITIONS["ATS004"]["name"],
                    severity="note",
                    companyName=name,
                    companySlug=slug,
                    ats=ats,
                    message=f"{name} ({ats}) geo/remote signal: {'; '.join(geo_reasons)}.",
                    artifactUri=artifact_uri,
                    line=line,
                    evidence={
                        "newGeographies": new_geos,
                        "countries": countries,
                        "remoteRatioPct": remote_pct,
                        "remoteRatioDeltaPp": remote_delta,
                    },
                )
            )

    return findings


def analyze_snapshot(
    payload: Any,
    *,
    mode: str = "local",
    baseline_payload: Any = None,
    keywords: Sequence[str] = (),
    remote_only: bool = False,
    min_velocity: int = 0,
    surge_only: bool = False,
    input_path: Optional[str] = None,
    artifact_uri: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Evaluate hiring-intent signals, optional baseline diff, and ATS001-ATS004 alerts
    from raw jobs or precomputed company signals.
    """
    jobs, precomputed = parse_input_payload(payload)

    if remote_only and jobs:
        jobs = [j for j in jobs if j.get("isRemote")]

    if jobs:
        grouped: Dict[str, List[Dict[str, Any]]] = {}
        for job in jobs:
            grouped.setdefault(job["companySlug"], []).append(job)
        companies = [_compute_company_signal(co_jobs, watch_keywords=keywords) for co_jobs in grouped.values()]
    else:
        companies = [_normalize_precomputed_signal(sig, watch_keywords=keywords) for sig in precomputed]

    ranked = rank_outbound_accounts(
        companies,
        require_surge=surge_only,
        min_velocity=min_velocity,
    )

    diff: Optional[Dict[str, Any]] = None
    if baseline_payload is not None:
        base_jobs, base_pre = parse_input_payload(baseline_payload)
        if base_jobs:
            base_grouped: Dict[str, List[Dict[str, Any]]] = {}
            for bj in base_jobs:
                base_grouped.setdefault(bj["companySlug"], []).append(bj)
            base_companies = [_compute_company_signal(bjobs) for bjobs in base_grouped.values()]
        else:
            base_companies = [_normalize_precomputed_signal(bs) for bs in base_pre]

        diff = compute_baseline_diff(ranked, jobs, base_companies, base_jobs)
        for co in ranked:
            cd = diff["perCompany"].get(co["companySlug"])
            if cd:
                co["roleDelta"] = cd["roleDelta"]
                co["roleGrowthPct"] = cd["roleGrowthPct"]
                co["newGeographies"] = cd["newGeographies"]

    resolved_uri = artifact_uri or (Path(input_path).as_posix() if input_path else "ats-hiring-signals-report.json")
    line_map = _find_company_line_numbers(input_path, [c["companySlug"] for c in ranked])
    findings = evaluate_signal_findings(ranked, diff=diff, artifact_uri=resolved_uri, line_map=line_map)

    finding_counts: Counter[str] = Counter(f.companySlug for f in findings)
    finding_rules: Dict[str, List[str]] = {}
    for f in findings:
        finding_rules.setdefault(f.companySlug, []).append(f.ruleId)
    for co in ranked:
        co["alertCount"] = finding_counts.get(co["companySlug"], 0)
        co["alertRules"] = finding_rules.get(co["companySlug"], [])

    total_jobs = len(jobs) if jobs else sum(int(c.get("totalOpenRoles") or 0) for c in ranked)
    total_remote = sum(int(c.get("remoteRolesCount") or 0) for c in ranked)
    remote_share_pct = round((total_remote / total_jobs) * 100) if total_jobs else 0

    return {
        "schemaVersion": SCHEMA_VERSION,
        "generatedAt": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "mode": mode,
        "summary": {
            "companiesAnalyzed": len(ranked),
            "totalJobs": total_jobs,
            "signalCount": len(findings),
            "surgingCompanies": sum(1 for c in ranked if c.get("hiringSurge")),
            "remoteRatioPct": remote_share_pct,
            "baselineCompared": baseline_payload is not None,
        },
        "companies": ranked,
        "findings": [f.to_dict() for f in findings],
        "diff": diff,
        "jobs": jobs,
    }


def get_demo_jobs() -> List[Dict[str, Any]]:
    """
    Deterministic, zero-auth realistic demo dataset spanning 4 ATS engines
    (Greenhouse, Ashby, Lever, SmartRecruiters) showcasing ATS001-ATS004 alerts.
    """
    return [
        # Acme Cloud (Greenhouse) — Surging + AI/ML + Security + VP Eng + Multi-Geo Remote
        {
            "jobUid": "greenhouse:acme-cloud:101",
            "ats": "greenhouse",
            "companySlug": "acme-cloud",
            "companyName": "Acme Cloud",
            "boardUrl": "https://job-boards.greenhouse.io/acme-cloud",
            "title": "VP of Engineering, AI Platform",
            "department": "Engineering",
            "location": "San Francisco, CA (Remote)",
            "country": "United States",
            "isRemote": True,
            "workplaceType": "remote",
            "salaryMin": 290000,
            "salaryMax": 340000,
            "salaryCurrency": "USD",
            "techStack": ["Python", "PyTorch", "Kubernetes", "LLM / GenAI", "MCP"],
            "daysSincePosted": 2,
        },
        {
            "jobUid": "greenhouse:acme-cloud:102",
            "ats": "greenhouse",
            "companySlug": "acme-cloud",
            "companyName": "Acme Cloud",
            "boardUrl": "https://job-boards.greenhouse.io/acme-cloud",
            "title": "Staff Machine Learning Engineer (LLM Inference)",
            "department": "AI Research",
            "location": "Remote - United States",
            "country": "United States",
            "isRemote": True,
            "workplaceType": "remote",
            "salaryMin": 230000,
            "salaryMax": 270000,
            "salaryCurrency": "USD",
            "techStack": ["Python", "PyTorch", "CUDA", "Kubernetes", "LLM / GenAI"],
            "daysSincePosted": 3,
        },
        {
            "jobUid": "greenhouse:acme-cloud:103",
            "ats": "greenhouse",
            "companySlug": "acme-cloud",
            "companyName": "Acme Cloud",
            "boardUrl": "https://job-boards.greenhouse.io/acme-cloud",
            "title": "Senior Application Security Engineer (SOC 2 & Cloud)",
            "department": "Security",
            "location": "London, United Kingdom (Remote)",
            "country": "United Kingdom",
            "isRemote": True,
            "workplaceType": "remote",
            "salaryMin": 185000,
            "salaryMax": 215000,
            "salaryCurrency": "USD",
            "techStack": ["AWS", "Terraform", "Kubernetes", "SOC 2"],
            "daysSincePosted": 4,
        },
        {
            "jobUid": "greenhouse:acme-cloud:104",
            "ats": "greenhouse",
            "companySlug": "acme-cloud",
            "companyName": "Acme Cloud",
            "boardUrl": "https://job-boards.greenhouse.io/acme-cloud",
            "title": "Enterprise Account Executive, EMEA",
            "department": "Sales",
            "location": "Berlin, Germany (Hybrid)",
            "country": "Germany",
            "isRemote": False,
            "workplaceType": "hybrid",
            "salaryMin": 170000,
            "salaryMax": 220000,
            "salaryCurrency": "USD",
            "techStack": ["Salesforce", "HubSpot"],
            "daysSincePosted": 5,
        },
        {
            "jobUid": "greenhouse:acme-cloud:105",
            "ats": "greenhouse",
            "companySlug": "acme-cloud",
            "companyName": "Acme Cloud",
            "boardUrl": "https://job-boards.greenhouse.io/acme-cloud",
            "title": "Senior AI Agent Infrastructure Engineer",
            "department": "AI Research",
            "location": "Remote - Canada",
            "country": "Canada",
            "isRemote": True,
            "workplaceType": "remote",
            "salaryMin": 200000,
            "salaryMax": 240000,
            "salaryCurrency": "USD",
            "techStack": ["TypeScript", "Python", "MCP", "LangChain", "Docker"],
            "daysSincePosted": 1,
        },
        {
            "jobUid": "greenhouse:acme-cloud:106",
            "ats": "greenhouse",
            "companySlug": "acme-cloud",
            "companyName": "Acme Cloud",
            "boardUrl": "https://job-boards.greenhouse.io/acme-cloud",
            "title": "Senior Data Platform Engineer",
            "department": "Data",
            "location": "New York, NY",
            "country": "United States",
            "isRemote": False,
            "workplaceType": "onsite",
            "salaryMin": 195000,
            "salaryMax": 225000,
            "salaryCurrency": "USD",
            "techStack": ["ClickHouse", "Kafka", "Python", "Snowflake"],
            "daysSincePosted": 6,
        },
        # Northstar AI (Ashby) — AI + Leadership + Remote
        {
            "jobUid": "ashby:northstar-ai:201",
            "ats": "ashby",
            "companySlug": "northstar-ai",
            "companyName": "Northstar AI",
            "boardUrl": "https://jobs.ashbyhq.com/northstar-ai",
            "title": "Head of Security & Trust",
            "department": "Security",
            "location": "Remote - United States",
            "country": "United States",
            "isRemote": True,
            "workplaceType": "remote",
            "salaryMin": 240000,
            "salaryMax": 280000,
            "salaryCurrency": "USD",
            "techStack": ["AWS", "SOC 2", "Kubernetes"],
            "daysSincePosted": 5,
        },
        {
            "jobUid": "ashby:northstar-ai:202",
            "ats": "ashby",
            "companySlug": "northstar-ai",
            "companyName": "Northstar AI",
            "boardUrl": "https://jobs.ashbyhq.com/northstar-ai",
            "title": "Applied AI Engineer (RAG & Tool Use)",
            "department": "Engineering",
            "location": "Remote - Global",
            "country": "Global / Remote",
            "isRemote": True,
            "workplaceType": "remote",
            "salaryMin": 190000,
            "salaryMax": 230000,
            "salaryCurrency": "USD",
            "techStack": ["Python", "TypeScript", "RAG", "LLM / GenAI", "PostgreSQL"],
            "daysSincePosted": 9,
        },
        {
            "jobUid": "ashby:northstar-ai:203",
            "ats": "ashby",
            "companySlug": "northstar-ai",
            "companyName": "Northstar AI",
            "boardUrl": "https://jobs.ashbyhq.com/northstar-ai",
            "title": "Enterprise Solutions Engineer",
            "department": "Sales",
            "location": "San Francisco, CA (Hybrid)",
            "country": "United States",
            "isRemote": False,
            "workplaceType": "hybrid",
            "salaryMin": 175000,
            "salaryMax": 205000,
            "salaryCurrency": "USD",
            "techStack": ["TypeScript", "Node.js", "Next.js"],
            "daysSincePosted": 14,
        },
        # Helios Fintech (Lever) — Steady GTM + EU expansion
        {
            "jobUid": "lever:helios-fintech:301",
            "ats": "lever",
            "companySlug": "helios-fintech",
            "companyName": "Helios Fintech",
            "boardUrl": "https://jobs.lever.co/helios-fintech",
            "title": "Senior Backend Engineer (Payments)",
            "department": "Engineering",
            "location": "Amsterdam, Netherlands",
            "country": "Netherlands",
            "isRemote": False,
            "workplaceType": "onsite",
            "techStack": ["Go", "PostgreSQL", "Kafka", "AWS"],
            "daysSincePosted": 18,
        },
        {
            "jobUid": "lever:helios-fintech:302",
            "ats": "lever",
            "companySlug": "helios-fintech",
            "companyName": "Helios Fintech",
            "boardUrl": "https://jobs.lever.co/helios-fintech",
            "title": "Enterprise Account Executive",
            "department": "Sales",
            "location": "Dublin, Ireland (Hybrid)",
            "country": "Ireland",
            "isRemote": False,
            "workplaceType": "hybrid",
            "techStack": ["Salesforce"],
            "daysSincePosted": 22,
        },
        # Vanguard Ops (SmartRecruiters) — Security + Infra
        {
            "jobUid": "smartrecruiters:vanguard-ops:401",
            "ats": "smartrecruiters",
            "companySlug": "vanguard-ops",
            "companyName": "Vanguard Ops",
            "boardUrl": "https://jobs.smartrecruiters.com/vanguard-ops",
            "title": "Staff Site Reliability Engineer",
            "department": "Platform",
            "location": "Singapore",
            "country": "Singapore",
            "isRemote": False,
            "workplaceType": "onsite",
            "techStack": ["Kubernetes", "Terraform", "GCP", "Go"],
            "daysSincePosted": 11,
        },
    ]
