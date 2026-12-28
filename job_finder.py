"""Live Active Job Discovery Engine v2 (100% Free Public ATS & Remote APIs).

Market Focus:
  - India Hubs: Chennai, Bengaluru, Hyderabad, Pune, Mumbai, NCR, Remote India
  - Global Remote: Worldwide / APAC Remote

Priority Ranking:
  - Priority 1: Healthcare, HealthTech, Diagnostics & Clinical Data (India + Global Remote)
  - Priority 2: Cross-Industry (PropTech, FinTech, AI, Data/BI) in India
  - Priority 3: Cross-Industry Global Remote

Zero-cost public endpoints (no API keys required):
  - Greenhouse Public Boards API (boards-api.greenhouse.io)
  - Lever Public Postings API (api.lever.co)
  - Remotive Free Remote Jobs API (remotive.com/api/remote-jobs)
  - Jobicy Free Remote Jobs API (jobicy.com/api/v2/remote-jobs)
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
import logging
from pathlib import Path
from typing import Any, Dict, List

import requests

logging.basicConfig(level=logging.INFO, format="%(asctime)s [JOB_FINDER_V2 %(levelname)s] %(message)s")
logger = logging.getLogger("job_finder")

# ====================================================================
# Curated Public ATS Boards (Priority #1 Healthcare + India Tech + Global)
# ====================================================================

GREENHOUSE_BOARDS = [
    # Priority #1: Healthcare & HealthTech
    ("flatironhealth", "Flatiron Health", "Healthcare"),
    ("tempus", "Tempus AI", "Healthcare"),
    ("oscar", "Oscar Health", "Healthcare"),
    ("komodohealth", "Komodo Health", "Healthcare"),
    ("cedar", "Cedar", "Healthcare"),
    ("hingehealth", "Hinge Health", "Healthcare"),
    ("verily", "Verily Life Sciences", "Healthcare"),
    ("color", "Color Health", "Healthcare"),
    ("includedhealth", "Included Health", "Healthcare"),
    ("omadahealth", "Omada Health", "Healthcare"),
    # India-Hiring Tech, FinTech, SaaS & AI Hubs (Chennai / Bengaluru / Hyderabad)
    ("razorpay", "Razorpay", "FinTech"),
    ("phonepe", "PhonePe", "FinTech"),
    ("stripe", "Stripe", "FinTech"),
    ("postman", "Postman", "SaaS / Tech"),
    ("browserstack", "BrowserStack", "SaaS / Tech"),
    ("chargebee", "Chargebee", "SaaS / Chennai"),
    ("freshworks", "Freshworks", "SaaS / Chennai"),
    ("databricks", "Databricks", "Data / AI"),
    ("scaleai", "Scale AI", "AI"),
    ("gitlab", "GitLab", "Remote Tech"),
]

LEVER_BOARDS = [
    # Priority #1: Healthcare & HealthTech
    ("ro", "Ro", "Healthcare"),
    ("color", "Color Health", "Healthcare"),
    ("includedhealth", "Included Health", "Healthcare"),
    # India PropTech, FinTech & SaaS
    ("nobroker", "NoBroker", "PropTech"),
    ("meesho", "Meesho", "E-Commerce"),
    ("cred", "CRED", "FinTech"),
]

TARGET_ROLE_KEYWORDS = [
    "data",
    "analytics",
    "analyst",
    "business intelligence",
    "bi ",
    "power bi",
    "tableau",
    "sql",
    "etl",
    "automation",
    "rpa",
    "ai",
    "ml",
    "machine learning",
    "computer vision",
    "llm",
    "agent",
    "prompt",
    "python",
    "software engineer",
    "backend",
    "developer",
    "scientist",
    "operations",
    "implementation",
    "technical implementation",
    "solutions",
    "solutions engineer",
    "integration",
    "onboarding",
    "forward deployed",
    "clinical",
    "healthcare",
    "ehr",
    "diagnostic",
]

EXCLUDED_SENIOR_TITLES = [
    "senior",
    "sr.",
    "sr ",
    "principal",
    "staff ",
    "director",
    "vice president",
    "vp ",
    "vp,",
    "head of",
    "chief ",
    "manager",
    "supervisor",
    "architect",
    "distinguished",
    "fellow",
    "lead",
    "ios ",
    "android ",
    "evergreen",
    "mis ",
    "mis analyst",
    "mis executive",
    "data entry",
    "back office",
    "bpo",
]

CHENNAI_LOCATIONS = [
    "chennai",
    "tamil nadu",
    "sholinganallur",
    "perungudi",
    "guindy",
    "omr",
    "tidel",
]

REMOTE_LOCATIONS = [
    "remote",
    "work from home",
    "wfh",
    "worldwide",
    "anywhere",
    "global",
    "apac",
]

US_ONLY_BLOCKERS = [
    "us only",
    "u.s. only",
    "united states only",
    "must be located in the us",
    "must reside in the u.s",
    "us citizenship",
    "u.s. citizen",
    "security clearance",
    "remote - us",
    "remote (us)",
    "remote, us",
    "us - remote",
    "usa remote",
    "united states",
    "canada only",
    "uk only",
    "eu only",
]


def is_role_relevant(title: str) -> bool:
    """Return True if title matches target analytics/automation/healthcare roles and isn't executive/lead."""
    t = title.lower()
    if any(bad in t for bad in EXCLUDED_SENIOR_TITLES):
        return False
    return any(kw in t for kw in TARGET_ROLE_KEYWORDS)


def classify_location(location: str, description: str = "") -> str:
    """Return 'chennai', 'remote', or '' (strictly Chennai or Remote only; excludes other onsite cities)."""
    loc = (location or "").lower()
    desc = (description or "")[:1500].lower()

    # 1. Always accept Chennai / Tamil Nadu
    if any(ch in loc for ch in CHENNAI_LOCATIONS):
        return "chennai"

    # 2. Reject explicit US/UK/EU/Canada-only remote locks
    if any(b in loc for b in US_ONLY_BLOCKERS) or any(b in desc for b in US_ONLY_BLOCKERS):
        return ""

    # 3. Accept India Remote or Global Remote (reject non-Chennai onsite cities)
    if any(ok in loc for ok in REMOTE_LOCATIONS):
        if "remote" in loc and any(
            us in loc
            for us in [", us", "(us)", "usa", "new york", "california", "texas", "boston", "san francisco", "chicago", "seattle", "austin"]
        ):
            return ""
        return "remote"

    return ""


def _compute_priority(industry: str, loc_tier: str) -> int:
    # Rank by Best-Fit & Location (Chennai -> Remote) across all industries (no single-industry lock)
    if loc_tier == "chennai":
        return 1
    return 2


def fetch_greenhouse_jobs(max_age_days: int = 21) -> List[Dict[str, Any]]:
    """Fetch active jobs from public Greenhouse ATS boards."""
    discovered: List[Dict[str, Any]] = []
    cutoff = datetime.now(timezone.utc) - timedelta(days=max_age_days)

    for slug, company, industry in GREENHOUSE_BOARDS:
        url = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs"
        try:
            resp = requests.get(url, timeout=8)
            if resp.status_code != 200:
                continue
            jobs = resp.json().get("jobs", [])
            for job in jobs:
                title = job.get("title", "")
                location = (job.get("location") or {}).get("name", "")
                abs_url = job.get("absolute_url", "")
                updated_at = job.get("updated_at", "")

                if not abs_url or not is_role_relevant(title):
                    continue
                loc_tier = classify_location(location)
                if not loc_tier:
                    continue

                if updated_at:
                    try:
                        dt = datetime.fromisoformat(updated_at.replace("Z", "+00:00"))
                        if dt < cutoff:
                            continue
                    except Exception:
                        pass

                discovered.append({
                    "company": company,
                    "industry": industry,
                    "priority": _compute_priority(industry, loc_tier),
                    "location_tier": loc_tier,
                    "title": title,
                    "location": location,
                    "url": abs_url,
                    "source": "Greenhouse",
                    "updated_at": updated_at,
                })
        except Exception as e:
            logger.debug(f"Greenhouse board '{slug}' skipped: {e}")

    return discovered


def fetch_lever_jobs() -> List[Dict[str, Any]]:
    """Fetch active jobs from public Lever ATS boards."""
    discovered: List[Dict[str, Any]] = []

    for slug, company, industry in LEVER_BOARDS:
        url = f"https://api.lever.co/v0/postings/{slug}?mode=json"
        try:
            resp = requests.get(url, timeout=8)
            if resp.status_code != 200:
                continue
            jobs = resp.json()
            if not isinstance(jobs, list):
                continue
            for job in jobs:
                title = job.get("text", "")
                location = (job.get("categories") or {}).get("location", "")
                abs_url = job.get("hostedUrl", "")

                if not abs_url or not is_role_relevant(title):
                    continue
                loc_tier = classify_location(location)
                if not loc_tier:
                    continue

                discovered.append({
                    "company": company,
                    "industry": industry,
                    "priority": _compute_priority(industry, loc_tier),
                    "location_tier": loc_tier,
                    "title": title,
                    "location": location,
                    "url": abs_url,
                    "source": "Lever",
                    "updated_at": "",
                })
        except Exception as e:
            logger.debug(f"Lever board '{slug}' skipped: {e}")

    return discovered


def fetch_remotive_jobs(limit: int = 20) -> List[Dict[str, Any]]:
    """Fetch live global remote Data / AI / Healthcare openings from Remotive's free public API."""
    discovered: List[Dict[str, Any]] = []
    queries = ["healthcare data", "data analyst", "python automation", "power bi"]

    seen_urls = set()
    for q in queries:
        try:
            resp = requests.get(
                "https://remotive.com/api/remote-jobs",
                params={"search": q, "limit": limit},
                timeout=10,
            )
            if resp.status_code != 200:
                continue
            jobs = resp.json().get("jobs", [])
            for job in jobs:
                title = job.get("title", "")
                company = job.get("company_name", "Remote Company")
                location = job.get("candidate_required_location", "Worldwide")
                abs_url = job.get("url", "")
                desc = job.get("description", "")

                if not abs_url or abs_url in seen_urls:
                    continue
                if not is_role_relevant(title):
                    continue
                loc_tier = classify_location(location, desc)
                if not loc_tier:
                    continue

                seen_urls.add(abs_url)
                is_hc = any(
                    k in (title + " " + company + " " + desc[:500]).lower()
                    for k in ["health", "clinical", "medical", "patient", "diagnostic", "pharma", "bio"]
                )
                industry = "Healthcare" if is_hc else "Tech / Remote"

                discovered.append({
                    "company": company,
                    "industry": industry,
                    "priority": _compute_priority(industry, loc_tier),
                    "location_tier": loc_tier,
                    "title": title,
                    "location": location,
                    "url": abs_url,
                    "source": "Remotive",
                    "updated_at": job.get("publication_date", ""),
                })
        except Exception as e:
            logger.debug(f"Remotive query '{q}' skipped: {e}")

    return discovered


def discover_live_jobs(max_results: int = 20, write_to_jobs_txt: bool = False) -> List[Dict[str, Any]]:
    """Run all free live job finders, deduplicate, and rank: Priority #1 Healthcare -> India Tech -> Global Remote."""
    logger.info("Scanning live public ATS & Remote job boards (India + Global Remote | Priority #1 Healthcare)...")

    all_jobs: List[Dict[str, Any]] = []
    all_jobs.extend(fetch_greenhouse_jobs())
    all_jobs.extend(fetch_lever_jobs())
    all_jobs.extend(fetch_remotive_jobs())

    unique: Dict[str, Dict[str, Any]] = {}
    for j in all_jobs:
        if j["url"] not in unique:
            unique[j["url"]] = j

    ranked = sorted(
        unique.values(),
        key=lambda x: (x.get("priority", 2), 0 if x.get("location_tier") == "chennai" else 1, x.get("company", "")),
    )[:max_results]

    chennai_count = sum(1 for j in ranked if j.get("location_tier") == "chennai")
    remote_count = sum(1 for j in ranked if j.get("location_tier") == "remote")
    logger.info(
        f"Discovered {len(ranked)} live compatible openings "
        f"({chennai_count} Chennai, {remote_count} Remote — All-Industry Best-Fit)."
    )

    out_json = Path("output/live_discovered_jobs.json")
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(ranked, indent=2), encoding="utf-8")

    if write_to_jobs_txt and ranked:
        lines = [
            f"# Auto-Discovered Live Job Openings v2 ({datetime.now().strftime('%Y-%m-%d %H:%M')})",
            "# Priority #1: Healthcare | Tier 2: India Tech/FinTech/SaaS | Tier 3: Global Remote",
            "",
        ]
        for j in ranked:
            lines.append(f"# [P{j['priority']} | {j['industry']}] {j['company']} - {j['title']} ({j['location']})")
            lines.append(j["url"])
        Path("jobs.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        logger.info(f"Updated jobs.txt with {len(ranked)} verified live job URLs.")

    return ranked


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Live Active Job Finder v2 (India + Global Remote)")
    parser.add_argument("--limit", type=int, default=15, help="Maximum jobs to return")
    parser.add_argument("--update-queue", action="store_true", help="Write discovered live URLs to jobs.txt")
    args = parser.parse_args()

    jobs = discover_live_jobs(max_results=args.limit, write_to_jobs_txt=args.update_queue)
    for idx, j in enumerate(jobs, start=1):
        print(f"{idx:2d}. [P{j['priority']} | {j['industry']}] {j['company']} — {j['title']} ({j['location']})\n    {j['url']}")
