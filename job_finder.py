"""Live Active Job Discovery Engine v3 (Open-Web LinkedIn/Indeed + 45+ ATS Boards).

Market Focus:
  - Strictly Chennai & Remote (India Remote / Global Remote)
  - Experience Band: 0–3 years (excludes Senior/Lead/Manager/MIS/Data Entry)
  - Best-Fit All-Industry: AI Automation, Data/BI Analytics, Technical Implementation & Healthcare

Free Open-Web Sources (Zero API Keys, $0):
  1. Live LinkedIn Jobs & Indeed India Search:
     - Uses python-jobspy (LinkedIn + Indeed India) when available
     - Plus pure-Python LinkedIn Public Guest Jobs API fetcher (works everywhere, zero C-ext)
  2. 45+ India/Chennai SaaS, FinTech, AI & HealthTech ATS Boards:
     - Greenhouse Public Boards API
     - Lever Public Postings API
     - Ashby Public Job Boards API
  3. Remotive Free Remote Jobs API
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import html as html_lib
import json
import logging
from pathlib import Path
import re
from typing import Any, Dict, List
from urllib.parse import quote_plus

import requests

logging.basicConfig(level=logging.INFO, format="%(asctime)s [JOB_FINDER_V3 %(levelname)s] %(message)s")
logger = logging.getLogger("job_finder")

# ====================================================================
# 1. Expanded India/Chennai SaaS, Tech, AI & HealthTech ATS Boards
# ====================================================================

GREENHOUSE_BOARDS = [
    # Chennai & India SaaS / Implementation / FinTech / AI Hubs
    ("freshworks", "Freshworks", "SaaS / Chennai"),
    ("chargebee", "Chargebee", "SaaS / Chennai"),
    ("rocketlane", "Rocketlane", "SaaS / Chennai"),
    ("kissflow", "Kissflow", "SaaS / Chennai"),
    ("superops", "SuperOps", "SaaS / Chennai"),
    ("plivo", "Plivo", "SaaS / India"),
    ("postman", "Postman", "SaaS / India"),
    ("browserstack", "BrowserStack", "SaaS / India"),
    ("razorpay", "Razorpay", "FinTech / India"),
    ("phonepe", "PhonePe", "FinTech / India"),
    ("groww", "Groww", "FinTech / India"),
    ("swiggy", "Swiggy", "Tech / India"),
    ("whatfix", "Whatfix", "SaaS / India"),
    ("clevertap", "CleverTap", "SaaS / India"),
    ("moengage", "MoEngage", "SaaS / India"),
    ("darwinbox", "Darwinbox", "SaaS / India"),
    ("hasura", "Hasura", "Data / India"),
    ("atlan", "Atlan", "Data / Remote"),
    ("hevodata", "Hevo Data", "Data / India"),
    ("gupshup", "Gupshup", "AI / Automation"),
    ("druva", "Druva", "Cloud / India"),
    ("mindtickle", "Mindtickle", "SaaS / India"),
    ("sprinklr", "Sprinklr", "AI / SaaS"),
    ("stripe", "Stripe", "FinTech"),
    ("databricks", "Databricks", "Data / AI"),
    ("scaleai", "Scale AI", "AI"),
    ("gitlab", "GitLab", "Remote Tech"),
    # HealthTech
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
]

LEVER_BOARDS = [
    ("nobroker", "NoBroker", "PropTech / India"),
    ("meesho", "Meesho", "E-Commerce / India"),
    ("cred", "CRED", "FinTech / India"),
    ("ro", "Ro", "Healthcare"),
    ("color", "Color Health", "Healthcare"),
    ("includedhealth", "Included Health", "Healthcare"),
    ("hevodata", "Hevo Data", "Data / India"),
    ("atlan", "Atlan", "Data / Remote"),
]

ASHBY_BOARDS = [
    ("atlan", "Atlan", "Startup / Data"),
    ("linear", "Linear", "Startup / SaaS"),
    ("supabase", "Supabase", "Startup / Data"),
    ("posthog", "PostHog", "Startup / Analytics"),
    ("langchain", "LangChain", "Startup / AI"),
    ("perplexity", "Perplexity", "Startup / AI"),
    ("replit", "Replit", "Startup / AI"),
    ("elevenlabs", "ElevenLabs", "Startup / AI"),
    ("airbyte", "Airbyte", "Startup / Data"),
    ("n8n", "n8n", "Startup / Automation"),
    ("everstage", "Everstage", "Startup / Chennai"),
    ("spendflo", "Spendflo", "Startup / Chennai"),
    ("facilio", "Facilio", "Startup / Chennai"),
    ("composio", "Composio", "Startup / AI"),
]

# Live Open-Web Search Queries (Chennai, Startups & India Remote)
OPEN_WEB_QUERIES = [
    ("Data Analyst", "Chennai, Tamil Nadu, India"),
    ("AI Automation Engineer", "Chennai, Tamil Nadu, India"),
    ("Implementation Engineer", "Chennai, Tamil Nadu, India"),
    ("AI Engineer startup", "Chennai, Tamil Nadu, India"),
    ("Data Analyst startup", "Chennai, Tamil Nadu, India"),
    ("Data Analyst", "Remote, India"),
    ("Technical Implementation Engineer", "Remote, India"),
    ("Automation Engineer startup", "Remote, India"),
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
    """Return True if title matches target roles and isn't executive/lead/MIS."""
    t = (title or "").lower()
    if any(bad in t for bad in EXCLUDED_SENIOR_TITLES):
        return False
    return any(kw in t for kw in TARGET_ROLE_KEYWORDS)


def classify_location(location: str, description: str = "") -> str:
    """Return 'chennai', 'remote', or '' (strictly Chennai or Remote only; excludes other onsite cities)."""
    loc = (location or "").lower()
    desc = (description or "")[:1500].lower()

    if any(ch in loc for ch in CHENNAI_LOCATIONS):
        return "chennai"

    if any(b in loc for b in US_ONLY_BLOCKERS) or any(b in desc for b in US_ONLY_BLOCKERS):
        return ""

    if any(ok in loc for ok in REMOTE_LOCATIONS):
        if "remote" in loc and any(
            us in loc
            for us in [", us", "(us)", "usa", "new york", "california", "texas", "boston", "san francisco", "chicago", "seattle", "austin"]
        ):
            return ""
        return "remote"

    return ""


def _compute_priority(industry: str, loc_tier: str) -> int:
    # Best-Fit All-Industry: Chennai first (P1), Remote second (P2)
    return 1 if loc_tier == "chennai" else 2


# ====================================================================
# Open-Web Source 1A: python-jobspy (LinkedIn + Indeed India)
# ====================================================================

def fetch_jobspy_open_web(results_per_query: int = 8) -> List[Dict[str, Any]]:
    """Query LinkedIn Jobs & Indeed India via python-jobspy when installed."""
    try:
        from jobspy import scrape_jobs
    except Exception:
        return []

    discovered: List[Dict[str, Any]] = []
    for query, loc in OPEN_WEB_QUERIES[:4]:
        try:
            df = scrape_jobs(
                site_name=["linkedin", "indeed"],
                search_term=query,
                location=loc,
                results_wanted=results_per_query,
                hours_old=168,  # Last 7 days
                country_indeed="India",
                verbose=0,
            )
            if df is None or df.empty:
                continue
            for _, row in df.iterrows():
                title = str(row.get("title") or "").strip()
                company = str(row.get("company") or "").strip()
                location = str(row.get("location") or loc).strip()
                job_url = str(row.get("job_url") or "").strip()
                is_remote = bool(row.get("is_remote"))

                if not job_url or not company or not is_role_relevant(title):
                    continue
                loc_str = f"{location} Remote" if is_remote and "remote" not in location.lower() else location
                loc_tier = classify_location(loc_str)
                if not loc_tier:
                    continue

                discovered.append({
                    "company": company,
                    "industry": "Open Web",
                    "priority": _compute_priority("Open Web", loc_tier),
                    "location_tier": loc_tier,
                    "title": title,
                    "location": loc_str,
                    "url": job_url,
                    "source": str(row.get("site") or "JobSpy").title(),
                    "updated_at": str(row.get("date_posted") or ""),
                })
        except Exception as e:
            logger.debug(f"JobSpy query '{query}' ({loc}) skipped: {e}")

    return discovered


# ====================================================================
# Open-Web Source 1B: Pure-Python LinkedIn Public Guest Jobs Fetcher
# ====================================================================

def fetch_linkedin_public_guest_jobs(limit_per_query: int = 10) -> List[Dict[str, Any]]:
    """Fetch fresh (<7 days) Chennai & India Remote jobs from LinkedIn's public guest search endpoint."""
    discovered: List[Dict[str, Any]] = []
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept-Language": "en-US,en;q=0.9",
    }

    for query, loc in OPEN_WEB_QUERIES:
        is_remote_query = "remote" in loc.lower()
        params = {
            "keywords": query,
            "location": "India" if is_remote_query else loc,
            "f_TPR": "r604800",  # Past 7 days
            "start": "0",
        }
        if is_remote_query:
            params["f_WT"] = "2"  # LinkedIn Remote filter

        url = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
        try:
            resp = requests.get(url, params=params, headers=headers, timeout=10)
            if resp.status_code != 200 or not resp.text:
                continue

            # Parse job cards cleanly with regex (zero lxml/C-ext dependency)
            cards = resp.text.split("<li>")[1:]
            count = 0
            for card in cards:
                if count >= limit_per_query:
                    break
                m_url = re.search(r'href="(https://[^"]*linkedin\.com/jobs/view/[^"?]+)', card)
                m_title = re.search(r'base-search-card__title[^>]*>\s*(.*?)\s*</h3>', card, re.S)
                m_comp = re.search(r'base-search-card__subtitle[^>]*>.*?(?:<a[^>]*>)?\s*([^<]+?)\s*(?:</a>)?\s*</h4>', card, re.S)
                m_loc = re.search(r'job-search-card__location[^>]*>\s*(.*?)\s*</span>', card, re.S)

                if not (m_url and m_title and m_comp):
                    continue

                job_url = html_lib.unescape(m_url.group(1)).strip()
                title = html_lib.unescape(re.sub(r"\s+", " ", m_title.group(1))).strip()
                company = html_lib.unescape(re.sub(r"\s+", " ", m_comp.group(1))).strip()
                location = html_lib.unescape(re.sub(r"\s+", " ", m_loc.group(1))).strip() if m_loc else loc

                if is_remote_query and "remote" not in location.lower():
                    location = f"{location} (Remote)"

                if not is_role_relevant(title):
                    continue
                loc_tier = classify_location(location)
                if not loc_tier:
                    continue

                discovered.append({
                    "company": company,
                    "industry": "LinkedIn Live",
                    "priority": _compute_priority("LinkedIn Live", loc_tier),
                    "location_tier": loc_tier,
                    "title": title,
                    "location": location,
                    "url": job_url,
                    "source": "LinkedIn",
                    "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
                })
                count += 1
        except Exception as e:
            logger.debug(f"LinkedIn guest query '{query}' ({loc}) skipped: {e}")

    return discovered


# ====================================================================
# Source 2: Greenhouse, Lever & Ashby Public ATS Boards
# ====================================================================

def fetch_greenhouse_jobs(max_age_days: int = 21) -> List[Dict[str, Any]]:
    discovered: List[Dict[str, Any]] = []
    cutoff = datetime.now(timezone.utc) - timedelta(days=max_age_days)

    for slug, company, industry in GREENHOUSE_BOARDS:
        url = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs"
        try:
            resp = requests.get(url, timeout=6)
            if resp.status_code != 200:
                continue
            for job in resp.json().get("jobs", []):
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
        except Exception:
            continue

    return discovered


def fetch_lever_jobs() -> List[Dict[str, Any]]:
    discovered: List[Dict[str, Any]] = []
    for slug, company, industry in LEVER_BOARDS:
        url = f"https://api.lever.co/v0/postings/{slug}?mode=json"
        try:
            resp = requests.get(url, timeout=6)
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
        except Exception:
            continue
    return discovered


def fetch_ashby_jobs() -> List[Dict[str, Any]]:
    """Fetch active jobs from public Ashby ATS boards."""
    discovered: List[Dict[str, Any]] = []
    for slug, company, industry in ASHBY_BOARDS:
        url = f"https://api.ashbyhq.com/posting-api/job-board/{slug}"
        try:
            resp = requests.get(url, timeout=6)
            if resp.status_code != 200:
                continue
            for job in resp.json().get("jobs", []):
                title = job.get("title", "")
                location = job.get("location", "") or ("Remote" if job.get("isRemote") else "")
                abs_url = job.get("jobUrl", "")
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
                    "source": "Ashby",
                    "updated_at": job.get("publishedAt", ""),
                })
        except Exception:
            continue
    return discovered


def fetch_remotive_jobs(limit: int = 15) -> List[Dict[str, Any]]:
    discovered: List[Dict[str, Any]] = []
    queries = ["data analyst", "python automation", "implementation", "power bi"]
    seen_urls = set()
    for q in queries:
        try:
            resp = requests.get("https://remotive.com/api/remote-jobs", params={"search": q, "limit": limit}, timeout=8)
            if resp.status_code != 200:
                continue
            for job in resp.json().get("jobs", []):
                title = job.get("title", "")
                company = job.get("company_name", "Remote Company")
                location = job.get("candidate_required_location", "Worldwide")
                abs_url = job.get("url", "")
                desc = job.get("description", "")

                if not abs_url or abs_url in seen_urls or not is_role_relevant(title):
                    continue
                loc_tier = classify_location(location, desc)
                if not loc_tier:
                    continue

                seen_urls.add(abs_url)
                discovered.append({
                    "company": company,
                    "industry": "Tech / Remote",
                    "priority": _compute_priority("Tech / Remote", loc_tier),
                    "location_tier": loc_tier,
                    "title": title,
                    "location": location,
                    "url": abs_url,
                    "source": "Remotive",
                    "updated_at": job.get("publication_date", ""),
                })
        except Exception:
            continue
    return discovered


def fetch_himalayas_startup_jobs(limit: int = 30) -> List[Dict[str, Any]]:
    """Fetch fresh remote startup openings from Himalayas free public startup API."""
    discovered: List[Dict[str, Any]] = []
    try:
        resp = requests.get("https://himalayas.app/jobs/api", params={"limit": limit}, timeout=10)
        if resp.status_code != 200:
            return []
        for job in resp.json().get("jobs", []):
            title = job.get("title", "")
            company = job.get("companyName", "Startup")
            restrictions = job.get("locationRestrictions") or []
            location = ", ".join(restrictions) if restrictions else "Worldwide Remote"
            abs_url = job.get("applicationLink") or job.get("guid") or ""
            desc = job.get("description", "")

            if not abs_url or not is_role_relevant(title):
                continue
            loc_tier = classify_location(location, desc)
            if not loc_tier:
                continue

            discovered.append({
                "company": company,
                "industry": "Startup / Remote",
                "priority": _compute_priority("Startup / Remote", loc_tier),
                "location_tier": loc_tier,
                "title": title,
                "location": location,
                "url": abs_url,
                "source": "Himalayas Startup",
                "updated_at": str(job.get("pubDate") or ""),
            })
    except Exception as e:
        logger.debug(f"Himalayas startup API skipped: {e}")
    return discovered


def fetch_jobicy_startup_jobs() -> List[Dict[str, Any]]:
    """Fetch fresh remote tech/data startup roles from Jobicy free public API."""
    discovered: List[Dict[str, Any]] = []
    for tag in ("data-science", "python", "dev"):
        try:
            resp = requests.get("https://jobicy.com/api/v2/remote-jobs", params={"count": 20, "tag": tag}, timeout=10)
            if resp.status_code != 200:
                continue
            for job in resp.json().get("jobs", []):
                title = html_lib.unescape(job.get("jobTitle", ""))
                company = html_lib.unescape(job.get("companyName", "Startup"))
                location = job.get("jobGeo", "Anywhere")
                abs_url = job.get("url", "")
                desc = job.get("jobExcerpt", "")

                if not abs_url or not is_role_relevant(title):
                    continue
                loc_tier = classify_location(location, desc)
                if not loc_tier:
                    continue

                discovered.append({
                    "company": company,
                    "industry": "Startup / Remote",
                    "priority": _compute_priority("Startup / Remote", loc_tier),
                    "location_tier": loc_tier,
                    "title": title,
                    "location": f"Remote ({location})",
                    "url": abs_url,
                    "source": "Jobicy Startup",
                    "updated_at": job.get("pubDate", ""),
                })
        except Exception:
            continue
    return discovered


def discover_live_jobs(max_results: int = 30, write_to_jobs_txt: bool = False) -> List[Dict[str, Any]]:
    """Run Open-Web LinkedIn/Indeed + Startup APIs (Himalayas/Jobicy) + 55+ ATS boards."""
    logger.info("Scanning Open-Web (LinkedIn/Indeed) + Startup APIs (Himalayas/Jobicy) + 55+ ATS Boards...")

    all_jobs: List[Dict[str, Any]] = []
    # 1. Open-Web Live Search (LinkedIn Guest + JobSpy LinkedIn/Indeed)
    all_jobs.extend(fetch_linkedin_public_guest_jobs(limit_per_query=8))
    all_jobs.extend(fetch_jobspy_open_web(results_per_query=6))
    # 2. Startup Remote APIs (Himalayas + Jobicy)
    all_jobs.extend(fetch_himalayas_startup_jobs(limit=30))
    all_jobs.extend(fetch_jobicy_startup_jobs())
    # 3. 55+ Curated Startup & Tech ATS Boards
    all_jobs.extend(fetch_greenhouse_jobs())
    all_jobs.extend(fetch_lever_jobs())
    all_jobs.extend(fetch_ashby_jobs())
    all_jobs.extend(fetch_remotive_jobs())

    # Deduplicate by normalized URL and company+title
    unique: Dict[str, Dict[str, Any]] = {}
    seen_ct = set()
    for j in all_jobs:
        ct_key = f"{j['company'].lower()}::{j['title'].lower()}"
        if j["url"] not in unique and ct_key not in seen_ct:
            unique[j["url"]] = j
            seen_ct.add(ct_key)

    ranked = sorted(
        unique.values(),
        key=lambda x: (x.get("priority", 2), 0 if x.get("source") == "LinkedIn" else 1, x.get("company", "")),
    )[:max_results]

    chennai_count = sum(1 for j in ranked if j.get("location_tier") == "chennai")
    remote_count = sum(1 for j in ranked if j.get("location_tier") == "remote")
    li_count = sum(1 for j in ranked if j.get("source") in ("LinkedIn", "Indeed"))
    logger.info(
        f"Discovered {len(ranked)} fresh openings "
        f"({chennai_count} Chennai, {remote_count} Remote | {li_count} from Live LinkedIn/Indeed)."
    )

    out_json = Path("output/live_discovered_jobs.json")
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(ranked, indent=2), encoding="utf-8")

    if write_to_jobs_txt and ranked:
        lines = [
            f"# Auto-Discovered Live Open-Web & ATS Jobs v3 ({datetime.now().strftime('%Y-%m-%d %H:%M')})",
            "# Chennai & Remote | 0-3 yrs | AI Automation, Data/BI & Implementation",
            "",
        ]
        for j in ranked:
            lines.append(f"# [{j['source']} | {j['location']}] {j['company']} - {j['title']}")
            lines.append(j["url"])
        Path("jobs.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")

    return ranked


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Live Open-Web & ATS Job Finder v3")
    parser.add_argument("--limit", type=int, default=20, help="Maximum jobs to return")
    parser.add_argument("--update-queue", action="store_true", help="Write discovered live URLs to jobs.txt")
    args = parser.parse_args()

    jobs = discover_live_jobs(max_results=args.limit, write_to_jobs_txt=args.update_queue)
    for idx, j in enumerate(jobs, start=1):
        print(f"{idx:2d}. [{j['source']}] {j['company']} — {j['title']} ({j['location']})\n    {j['url']}")
