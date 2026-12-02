"""Cloud Runner, Background Scheduler & Live Dashboard API for Zero-Cost Deployment.

Designed for zero-cost cloud platforms (Render, GitHub Actions, Docker).
Runs an autonomous background job discovery + 1-page ATS resume generator loop
every 6 hours (Priority #1 Healthcare + Cross-Industry) and serves a live web
dashboard with direct Apply links, Download Tailored PDF, and Download Sheet (.csv).
Email/Gmail inbox scanning is gated behind EMAIL_FEATURES_ENABLED (default: false).
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime
import logging
import os
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel
import uvicorn

from apply_agent import (
    generate_pdf_node,
    scrape_jd_node,
    tailor_resume_node,
)
from autopilot import process_single_job_fully_automated
from cold_email_agent import run_cold_outreach
from email_tracker import run_email_tracker
from job_finder import discover_live_jobs
from sheets_manager import LOCAL_FALLBACK_FILE, get_sheets_manager

load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("cloud_scheduler")

PORT = int(os.getenv("PORT", "8000"))
HOST = os.getenv("HOST", "0.0.0.0")
EMAIL_FEATURES_ENABLED = os.getenv("EMAIL_FEATURES_ENABLED", "false").strip().lower() == "true"
AUTO_DISCOVER_ENABLED = os.getenv("AUTO_DISCOVER_ENABLED", "true").strip().lower() == "true"
POLL_INTERVAL_SECONDS = int(os.getenv("EMAIL_POLL_INTERVAL", "900"))
DISCOVER_INTERVAL_SECONDS = int(os.getenv("DISCOVER_INTERVAL_SECONDS", "21600"))  # 6 hours
MAX_DAILY_APPLICATIONS = int(os.getenv("MAX_DAILY_APPLICATIONS", "5"))

OUTPUT_DIR = Path("output").resolve()
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# Background worker task handles
_inbox_task: Optional[asyncio.Task] = None
_discovery_task: Optional[asyncio.Task] = None


async def background_inbox_poller():
    """Optional background loop that scans Gmail for recruitment updates (when EMAIL_FEATURES_ENABLED=true)."""
    logger.info(f"Background email poller started. Polling every {POLL_INTERVAL_SECONDS} seconds.")
    while True:
        try:
            logger.info("Executing scheduled Gmail recruitment scan...")
            run_email_tracker(dry_run=False)
        except Exception as e:
            logger.error(f"Error in background email scan: {e}")
        await asyncio.sleep(POLL_INTERVAL_SECONDS)


async def run_auto_discovery_cycle(limit: int = MAX_DAILY_APPLICATIONS) -> int:
    """Discover fresh live jobs, tailor 1-page ATS resumes, and save to tracker sheet."""
    sheets_mgr = get_sheets_manager()
    existing_urls = {t.get("job_url", "").strip().lower() for t in sheets_mgr.get_tracked_companies()}

    jobs = discover_live_jobs(max_results=limit * 2, write_to_jobs_txt=True)
    processed = 0

    for job in jobs:
        if processed >= limit:
            break
        url = job.get("url", "").strip()
        if not url or url.lower() in existing_urls:
            continue

        try:
            logger.info(f"[Auto-Discover] Processing {job['company']} — {job['title']}")
            scraped = await scrape_jd_node({"job_url": url})
            jd_text = scraped.get("jd_text", "")

            tailored = tailor_resume_node({
                "job_url": url,
                "company_name": job["company"],
                "role_title": job["title"],
                "jd_text": jd_text,
            })

            if tailored.get("match_score", 0) < 65:
                logger.info(f"[Auto-Discover] Skipped {job['company']} (match score {tailored.get('match_score')}/100 < 65).")
                continue

            pdf_res = await generate_pdf_node(tailored)
            pdf_path = pdf_res.get("pdf_path", "")

            sheets_mgr.log_new_application(
                company=tailored.get("company_name", job["company"]),
                role=tailored.get("role_title", job["title"]),
                job_url=url,
                match_score=tailored.get("match_score", 85),
                missing_skills=tailored.get("missing_critical_skills", []),
                pdf_path=pdf_path,
                status="Resume Ready - Click Apply",
            )
            existing_urls.add(url.lower())
            processed += 1
            await asyncio.sleep(5)
        except Exception as e:
            logger.error(f"[Auto-Discover] Error processing {url}: {e}")

    logger.info(f"[Auto-Discover] Cycle complete. Added {processed} new tailored job(s) to tracker.")
    return processed


async def background_job_discovery_loop():
    """Continuous 6-hour autonomous job discovery + 1-page ATS resume generator."""
    logger.info(
        f"Autonomous job discovery loop started (interval={DISCOVER_INTERVAL_SECONDS}s, "
        f"max_per_cycle={MAX_DAILY_APPLICATIONS})."
    )
    # Wait briefly after boot so health checks pass immediately
    await asyncio.sleep(15)
    while True:
        try:
            await run_auto_discovery_cycle(limit=MAX_DAILY_APPLICATIONS)
        except Exception as e:
            logger.error(f"Error in background job discovery loop: {e}")
        await asyncio.sleep(DISCOVER_INTERVAL_SECONDS)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Start enabled background workers on server startup and clean up on shutdown."""
    global _inbox_task, _discovery_task
    logger.info(
        f"Initializing cloud agent services (AUTO_DISCOVER={AUTO_DISCOVER_ENABLED}, "
        f"EMAIL_FEATURES={EMAIL_FEATURES_ENABLED})..."
    )
    if AUTO_DISCOVER_ENABLED:
        _discovery_task = asyncio.create_task(background_job_discovery_loop())
    if EMAIL_FEATURES_ENABLED:
        _inbox_task = asyncio.create_task(background_inbox_poller())
    yield
    for task in (_discovery_task, _inbox_task):
        if task:
            task.cancel()
    logger.info("Background services stopped.")


app = FastAPI(
    title="Autonomous Job Application & Tailored Resume Agent",
    description="Zero-cost cloud worker and live dashboard for Priority #1 Healthcare + Cross-Industry job discovery and 1-page ATS resume generation.",
    version="2.1.0",
    lifespan=lifespan,
)


# ====================================================================
# Request Schemas
# ====================================================================

class ApplyRequest(BaseModel):
    job_url: str
    send_cold_email: bool = False
    cold_email_mode: str = "preview"  # "preview", "draft", or "send"
    target_recruiter_email: Optional[str] = None


class ColdEmailRequest(BaseModel):
    company_name: str
    role_title: str
    job_url: Optional[str] = None
    target_email: Optional[str] = None
    pdf_path: Optional[str] = None
    mode: str = "preview"


# ====================================================================
# Endpoints
# ====================================================================

@app.get("/health")
def health_check():
    """Cloud platform health probe (used by Render & UptimeRobot)."""
    return {
        "status": "healthy",
        "timestamp": datetime.now().isoformat(),
        "auto_discover_enabled": AUTO_DISCOVER_ENABLED,
        "discovery_active": _discovery_task is not None and not _discovery_task.done(),
        "email_features_enabled": EMAIL_FEATURES_ENABLED,
        "poller_active": _inbox_task is not None and not _inbox_task.done(),
    }


@app.get("/download/{filename}")
def download_pdf(filename: str):
    """Download a generated 1-page ATS PDF resume directly from the dashboard."""
    safe_name = os.path.basename(filename)
    if not safe_name.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files can be downloaded.")
    target = (OUTPUT_DIR / safe_name).resolve()
    if not str(target).startswith(str(OUTPUT_DIR)) or not target.exists():
        raise HTTPException(status_code=404, detail="Tailored PDF not found.")
    return FileResponse(path=str(target), media_type="application/pdf", filename=safe_name)


@app.get("/download-sheet")
def download_sheet():
    """Download the live applications tracker sheet (.csv) for Excel / Google Sheets."""
    csv_path = Path(LOCAL_FALLBACK_FILE).resolve()
    if not csv_path.exists():
        get_sheets_manager()  # Ensure initialized
    if not csv_path.exists():
        raise HTTPException(status_code=404, detail="Tracker CSV sheet not found.")
    return FileResponse(path=str(csv_path), media_type="text/csv", filename="applications_tracker.csv")


@app.get("/", response_class=HTMLResponse)
def dashboard():
    """Live web dashboard of discovered jobs, tailored 1-page PDFs, and CSV tracker export."""
    sheets_mgr = get_sheets_manager()
    tracked = sheets_mgr.get_tracked_companies()

    rows = []
    for t in reversed(tracked):
        pdf_raw = t.get("pdf_path", "")
        pdf_name = os.path.basename(pdf_raw) if pdf_raw else ""
        pdf_link = (
            f'<a href="/download/{pdf_name}" style="color: #059669; font-weight: 600; text-decoration: none;">Download PDF</a>'
            if pdf_name and (OUTPUT_DIR / pdf_name).exists()
            else '<span style="color: #94a3b8;">—</span>'
        )
        job_url = t.get("job_url", "")
        apply_link = (
            f'<a href="{job_url}" target="_blank" style="color: #2563eb; font-weight: 600; text-decoration: none;">Apply Now &rarr;</a>'
            if job_url.startswith("http")
            else '<span style="color: #64748b;">Local Test</span>'
        )
        rows.append(
            f"""<tr>
                <td style="padding: 10px; border-bottom: 1px solid #e2e8f0;"><b>{t.get('company')}</b></td>
                <td style="padding: 10px; border-bottom: 1px solid #e2e8f0;">{t.get('role')}</td>
                <td style="padding: 10px; border-bottom: 1px solid #e2e8f0;"><span style="background-color: #dbeafe; color: #1e40af; padding: 4px 8px; border-radius: 4px; font-weight: 600; font-size: 12px;">{t.get('status')}</span></td>
                <td style="padding: 10px; border-bottom: 1px solid #e2e8f0;">{pdf_link}</td>
                <td style="padding: 10px; border-bottom: 1px solid #e2e8f0;">{apply_link}</td>
            </tr>"""
        )

    rows_html = "".join(rows) if rows else (
        "<tr><td colspan='5' style='padding: 20px; text-align: center; color: #64748b;'>"
        "No jobs recorded yet. Click 'Discover Live Jobs' below to start.</td></tr>"
    )

    email_btn = (
        """<form action="/trigger-scan" method="post" style="display:inline;">
               <button type="submit" style="background: #475569;">Scan Inbox Now</button>
           </form>"""
        if EMAIL_FEATURES_ENABLED
        else ""
    )

    mode_badge = (
        f"Auto-Discover Every {DISCOVER_INTERVAL_SECONDS // 3600}h &bull; "
        f"Priority #1 Healthcare + Cross-Industry &bull; "
        f"Email: {'ON' if EMAIL_FEATURES_ENABLED else 'OFF'}"
    )

    html = f"""<!DOCTYPE html>
    <html>
    <head>
        <title>Job Application Agent Dashboard</title>
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <style>
            body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #f8fafc; color: #0f172a; margin: 0; padding: 24px; }}
            .card {{ max-width: 1020px; margin: 0 auto; background: white; border-radius: 12px; box-shadow: 0 4px 6px -1px rgb(0 0 0 / 0.1); padding: 24px; }}
            h1 {{ font-size: 24px; margin-bottom: 8px; color: #1e3a8a; }}
            .status-badge {{ display: inline-block; background: #dcfce7; color: #166534; padding: 4px 12px; border-radius: 9999px; font-size: 13px; font-weight: 600; margin-bottom: 20px; }}
            table {{ width: 100%; border-collapse: collapse; text-align: left; font-size: 14px; margin-top: 12px; }}
            th {{ background: #f1f5f9; padding: 10px; color: #475569; font-weight: 600; }}
            .actions {{ margin-top: 24px; display: flex; flex-wrap: wrap; gap: 12px; }}
            button, .btn {{ background: #2563eb; color: white; border: none; padding: 10px 18px; border-radius: 6px; font-weight: 600; cursor: pointer; text-decoration: none; font-size: 14px; display: inline-block; }}
            button:hover, .btn:hover {{ opacity: 0.92; }}
        </style>
    </head>
    <body>
        <div class="card">
            <h1>Autonomous Job Application &amp; Tailored Resume Agent</h1>
            <div class="status-badge">{mode_badge}</div>

            <div class="actions" style="margin-top: 0; margin-bottom: 18px;">
                <form action="/discover-jobs" method="post" style="display:inline;">
                    <button type="submit" style="background: #059669;">Discover Live Jobs Now</button>
                </form>
                <a href="/download-sheet" class="btn" style="background: #2563eb;">Download Tracker Sheet (.csv)</a>
                {email_btn}
            </div>

            <h3>Tracked Jobs &amp; Tailored 1-Page Resumes ({len(tracked)})</h3>
            <table>
                <thead>
                    <tr>
                        <th>Company</th>
                        <th>Role</th>
                        <th>Status</th>
                        <th>Tailored Resume</th>
                        <th>Action</th>
                    </tr>
                </thead>
                <tbody>
                    {rows_html}
                </tbody>
            </table>
        </div>
    </body>
    </html>"""
    return html


@app.post("/discover-jobs")
async def trigger_discover_jobs(background_tasks: BackgroundTasks, limit: int = 5):
    """Trigger immediate live job discovery + 1-page ATS resume generation in background."""
    background_tasks.add_task(run_auto_discovery_cycle, limit)
    return {
        "status": "Live job discovery & resume tailoring started in background",
        "max_jobs": limit,
        "priority": "Priority #1 Healthcare + Cross-Industry",
    }


@app.post("/trigger-scan")
def trigger_scan(background_tasks: BackgroundTasks):
    """Manual webhook trigger to scan Gmail (requires EMAIL_FEATURES_ENABLED=true)."""
    if not EMAIL_FEATURES_ENABLED:
        return {"status": "Skipped — EMAIL_FEATURES_ENABLED is currently false"}
    background_tasks.add_task(run_email_tracker, False)
    return {"status": "Gmail scan triggered in background"}


@app.post("/apply")
async def trigger_apply(payload: ApplyRequest, background_tasks: BackgroundTasks):
    """Trigger automated tailoring & logging for a specific job URL."""
    logger.info(f"Received API request to apply for: {payload.job_url}")
    effective_mode = payload.cold_email_mode if (EMAIL_FEATURES_ENABLED and payload.send_cold_email) else "preview"

    async def execute_apply():
        try:
            await process_single_job_fully_automated(
                job_url=payload.job_url,
                cold_email_mode=effective_mode,
                target_recruiter_email=payload.target_recruiter_email,
            )
        except Exception as e:
            logger.error(f"Error executing cloud autopilot workflow: {e}")

    background_tasks.add_task(execute_apply)
    return {
        "status": "Autopilot workflow initiated in background",
        "job_url": payload.job_url,
        "cold_email_enabled": EMAIL_FEATURES_ENABLED and payload.send_cold_email,
    }


@app.post("/cold-email")
async def trigger_cold_email(payload: ColdEmailRequest, background_tasks: BackgroundTasks):
    """Draft or dispatch personalized cold email (disabled unless EMAIL_FEATURES_ENABLED=true)."""
    effective_mode = payload.mode if EMAIL_FEATURES_ENABLED else "preview"

    async def execute_outreach():
        try:
            await run_cold_outreach(
                company_name=payload.company_name,
                role_title=payload.role_title,
                job_url=payload.job_url or f"https://{payload.company_name.lower().replace(' ', '')}.com/careers",
                pdf_path=payload.pdf_path,
                mode=effective_mode,
                target_email=payload.target_email,
            )
        except Exception as e:
            logger.error(f"Error executing cold email outreach: {e}")

    background_tasks.add_task(execute_outreach)
    return {
        "status": "Cold email outreach triggered in background",
        "company": payload.company_name,
        "role": payload.role_title,
        "mode": effective_mode,
    }


if __name__ == "__main__":
    logger.info(f"Starting Cloud Runner on {HOST}:{PORT}")
    uvicorn.run("scheduler:app", host=HOST, port=PORT, reload=False)
