"""Modular v2 Daily Pipeline Runner (Zero-Cost GitHub Actions & Local Entrypoint).

Orchestrates the redesigned v2 workflow:
  1. Loads existing applications_tracker.csv to prevent cross-day duplicates.
  2. Discovers fresh India + Global Remote jobs (Priority #1 Healthcare -> India Tech -> Global Remote).
  3. Scrapes live JDs, enforces Hard-Constraint Filter (0-4 yrs & India/Remote),
     runs Gemini zero-fabrication tailoring + 2-pass fact check.
  4. Renders crisp 1-Page ATS PDF resumes + LinkedIn DM / Cover Letter / Interview Prep packs.
  5. Persists all new matches to applications_tracker.csv.
  6. Writes output/daily_digest.md for automatic Daily GitHub Issue posting.
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import datetime
import json
import logging
import os
from pathlib import Path
from typing import Any, Dict, List

from dotenv import load_dotenv

from apply_agent import (
    generate_pdf_node,
    scrape_jd_node,
    tailor_resume_node,
)
from job_finder import discover_live_jobs
from outreach_pack import generate_outreach_pack
from sheets_manager import get_sheets_manager

load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s [V2_DAILY %(levelname)s] %(message)s")
logger = logging.getLogger("run_v2_daily")

OUTPUT_DIR = Path("output")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


async def run_daily_v2(max_jobs: int = 5) -> List[Dict[str, Any]]:
    """Run one complete v2 daily scout, tailor, outreach-pack, and digest cycle."""
    sheets_mgr = get_sheets_manager()
    existing_urls = {
        t.get("job_url", "").strip().lower()
        for t in sheets_mgr.get_tracked_companies()
        if t.get("job_url")
    }
    logger.info(f"Loaded {len(existing_urls)} previously tracked job URL(s) for deduplication.")

    discovered = discover_live_jobs(max_results=max(max_jobs * 4, 20), write_to_jobs_txt=True)
    results: List[Dict[str, Any]] = []

    for job in discovered:
        if len(results) >= max_jobs:
            break

        url = job.get("url", "").strip()
        if not url or url.lower() in existing_urls:
            continue

        company = job.get("company", "Target Company")
        title = job.get("title", "Data & Automation Analyst")
        industry = job.get("industry", "Tech")
        location = job.get("location", "Remote")

        try:
            logger.info(f"[{len(results) + 1}/{max_jobs}] Processing [P{job.get('priority', 2)}] {company} — {title} ({location})")
            scraped = await scrape_jd_node({"job_url": url})
            jd_text = scraped.get("jd_text", "")

            tailored = tailor_resume_node({
                "job_url": url,
                "company_name": company,
                "role_title": title,
                "jd_text": jd_text,
            })

            score = tailored.get("match_score", 0)
            if score < 65:
                logger.info(f"Skipped {company} — {title} (ATS Score {score}/100 < 65 or constraint mismatch).")
                continue

            pdf_res = await generate_pdf_node(tailored)
            pdf_path = pdf_res.get("pdf_path", "")

            pack = generate_outreach_pack(
                company_name=tailored.get("company_name", company),
                role_title=tailored.get("role_title", title),
                job_url=url,
                jd_text=jd_text,
                tailored_resume=tailored.get("tailored_resume", {}),
                master_profile=tailored.get("master_profile", {}),
                match_score=score,
                pdf_path=pdf_path,
            )

            app_id = sheets_mgr.log_new_application(
                company=tailored.get("company_name", company),
                role=tailored.get("role_title", title),
                job_url=url,
                match_score=score,
                missing_skills=tailored.get("missing_critical_skills", []),
                pdf_path=pdf_path,
                status="Resume & Pack Ready",
            )

            existing_urls.add(url.lower())
            results.append({
                "app_id": app_id,
                "company": tailored.get("company_name", company),
                "role": tailored.get("role_title", title),
                "industry": industry,
                "location": location,
                "score": score,
                "url": url,
                "pdf_filename": os.path.basename(pdf_path),
                "pack_filename": pack["pack_filename"],
                "hr_emails": pack.get("hr_emails", []),
                "linkedin_recruiters_url": pack.get("linkedin_recruiters_url", ""),
                "linkedin_dm": pack["linkedin_dm"],
            })

            await asyncio.sleep(3)
        except Exception as e:
            logger.error(f"Error processing {company} ({url}): {e}")

    write_daily_digest(results)
    logger.info(f"v2 Daily Pipeline finished: {len(results)} new matched job(s) ready.")
    return results


def write_daily_digest(results: List[Dict[str, Any]]) -> Path:
    """Create a crisp Markdown summary ready for Daily GitHub Issue posting."""
    today = datetime.now().strftime("%Y-%m-%d")
    digest_path = OUTPUT_DIR / "daily_digest.md"

    if not results:
        content = (
            f"## Daily Job Digest — {today}\n\n"
            "No brand-new matching openings found today (all discovered jobs were either already tracked or filtered out by experience/location constraints).\n"
        )
        digest_path.write_text(content, encoding="utf-8")
        return digest_path

    lines = [
        f"## Daily Job Digest — {today} ({len(results)} New Matches Ready)",
        "",
        "> **Priority #1:** Healthcare & HealthTech | **Markets:** India (Chennai / Bengaluru / Hyderabad / Remote India) + Global Remote",
        "> Download all tailored **1-Page ATS PDFs** and **Cover Letters** from the **Artifacts** section of today's GitHub Actions run.",
        "",
        "| # | Company | Role | Industry | Location | ATS Score | Action |",
        "|---|---|---|---|---|:---:|---|",
    ]
    for idx, r in enumerate(results, start=1):
        lines.append(
            f"| {idx} | **{r['company']}** | {r['role']} | {r['industry']} | {r['location']} | **{r['score']}%** | [Apply Now]({r['url']}) |"
        )

    lines.append("")
    lines.append("### Ready-to-Copy LinkedIn Recruiter DMs & Direct HR Contacts")
    lines.append("")
    for r in results:
        hr_list = ", ".join(f"`{e}`" for e in r.get("hr_emails", [])) or "Use LinkedIn link"
        li_link = r.get("linkedin_recruiters_url", "")
        lines.append(f"#### {r['company']} — {r['role']} (`{r['pdf_filename']}`)")
        lines.append(f"- **HR Emails:** {hr_list} | **[Find Recruiters on LinkedIn]({li_link})**")
        lines.append(f"```text\n{r['linkedin_dm']}\n```")
        lines.append("")

    digest_path.write_text("\n".join(lines), encoding="utf-8")
    (OUTPUT_DIR / "v2_daily_results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    logger.info(f"Wrote daily digest to {digest_path}")
    return digest_path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Modular v2 Daily Job Scout, Tailor & Digest Runner")
    parser.add_argument("--max-jobs", type=int, default=int(os.getenv("MAX_JOBS", "5")), help="Max new jobs per run")
    args = parser.parse_args()
    asyncio.run(run_daily_v2(max_jobs=args.max_jobs))
