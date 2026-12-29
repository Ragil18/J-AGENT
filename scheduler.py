"""Cloud Runner, Background Scheduler & Authenticated Live Dashboard API.

Designed for zero-cost cloud platforms (Render, GitHub Actions, Docker).
Runs an autonomous background job discovery + 1-page ATS resume generator loop
every 6 hours (Priority #1 Healthcare + Cross-Industry) and serves a hardened,
password-protected web dashboard with direct Apply links, Download Tailored PDF,
and Download Sheet (.csv).

Security Controls:
  - Fail-closed authentication middleware protecting dashboard, PDF/CSV downloads,
    API endpoints, and OpenAPI docs (only minimal /health probe is public).
  - HMAC-SHA256 signed session cookies (HttpOnly, SameSite=Lax, Secure on HTTPS).
  - Constant-time credential verification (hmac.compare_digest).
  - Per-IP brute-force rate limiting (5 failed attempts -> 15 min lockout).
  - CSRF protection on login/logout forms.
  - Strict security headers (CSP, X-Frame-Options: DENY, nosniff, no-referrer).
"""

from __future__ import annotations

import asyncio
import base64
from collections import defaultdict
from contextlib import asynccontextmanager
from datetime import datetime
import hashlib
import hmac
import html as html_lib
import logging
import os
from pathlib import Path
import secrets
import time
from typing import Dict, List, Optional
from urllib.parse import parse_qs

from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from jinja2 import Environment, FileSystemLoader
from pydantic import BaseModel
import re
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
from run_v2_daily import run_daily_v2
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

# ====================================================================
# Authentication & Security Configuration (Fail-Closed)
# ====================================================================

DASHBOARD_USERNAME = os.getenv("DASHBOARD_USERNAME", "ragil").strip() or "ragil"
_RAW_PASSWORD = os.getenv("DASHBOARD_PASSWORD", "").strip()
if not _RAW_PASSWORD:
    # Fail-closed: generate a strong ephemeral password if none configured
    _RAW_PASSWORD = secrets.token_urlsafe(16)
    logger.warning(
        "DASHBOARD_PASSWORD not set! Generated one-time secure password for this session: %s "
        "(Set DASHBOARD_PASSWORD in Render/env for a permanent password.)",
        _RAW_PASSWORD,
    )

# Pre-hash configured password with SHA-256 for constant-time comparison
_PASSWORD_DIGEST = hashlib.sha256(_RAW_PASSWORD.encode("utf-8")).hexdigest()
AUTH_SECRET_KEY = (os.getenv("AUTH_SECRET_KEY", "").strip() or secrets.token_hex(32)).encode("utf-8")

SESSION_COOKIE_NAME = "jagent_session"
CSRF_COOKIE_NAME = "jagent_csrf"
SESSION_TTL_SECONDS = int(os.getenv("SESSION_TTL_SECONDS", "43200"))  # 12 hours
MAX_LOGIN_ATTEMPTS = 5
LOCKOUT_SECONDS = 900  # 15 minutes

# Per-IP failed login attempt timestamps
_failed_attempts: Dict[str, List[float]] = defaultdict(list)

OUTPUT_DIR = Path("output").resolve()
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# Background worker task handles
_inbox_task: Optional[asyncio.Task] = None
_discovery_task: Optional[asyncio.Task] = None


# ====================================================================
# Crypto & Auth Helpers
# ====================================================================

def _get_client_ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for", "")
    if xff:
        return xff.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _is_https(request: Request) -> bool:
    proto = request.headers.get("x-forwarded-proto", request.url.scheme)
    return proto.lower() == "https"


def _is_ip_locked(ip: str) -> bool:
    now = time.time()
    recent = [ts for ts in _failed_attempts.get(ip, []) if now - ts < LOCKOUT_SECONDS]
    _failed_attempts[ip] = recent
    return len(recent) >= MAX_LOGIN_ATTEMPTS


def _record_failed_login(ip: str) -> int:
    now = time.time()
    recent = [ts for ts in _failed_attempts.get(ip, []) if now - ts < LOCKOUT_SECONDS]
    recent.append(now)
    _failed_attempts[ip] = recent
    return max(0, MAX_LOGIN_ATTEMPTS - len(recent))


def _clear_failed_logins(ip: str) -> None:
    _failed_attempts.pop(ip, None)


def create_session_token(username: str) -> str:
    """Create an HMAC-SHA256 signed, expiring session token."""
    exp = int(time.time()) + SESSION_TTL_SECONDS
    nonce = secrets.token_hex(8)
    payload = f"{username}|{exp}|{nonce}".encode("utf-8")
    sig = hmac.new(AUTH_SECRET_KEY, payload, hashlib.sha256).hexdigest()
    raw = f"{base64.urlsafe_b64encode(payload).decode('ascii')}.{sig}"
    return raw


def verify_session_token(token: Optional[str]) -> Optional[str]:
    """Verify signature and expiration of session cookie token."""
    if not token or "." not in token:
        return None
    try:
        b64_payload, provided_sig = token.rsplit(".", 1)
        payload = base64.urlsafe_b64decode(b64_payload.encode("ascii"))
        expected_sig = hmac.new(AUTH_SECRET_KEY, payload, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(provided_sig, expected_sig):
            return None
        parts = payload.decode("utf-8").split("|")
        if len(parts) != 3:
            return None
        username, exp_str, _ = parts
        if int(exp_str) < int(time.time()):
            return None
        if not hmac.compare_digest(username, DASHBOARD_USERNAME):
            return None
        return username
    except Exception:
        return None


def verify_credentials(username: str, password: str) -> bool:
    """Constant-time verification of username and password."""
    user_ok = hmac.compare_digest(username.strip(), DASHBOARD_USERNAME)
    pass_digest = hashlib.sha256(password.encode("utf-8")).hexdigest()
    pass_ok = hmac.compare_digest(pass_digest, _PASSWORD_DIGEST)
    return user_ok and pass_ok


# ====================================================================
# Background Workers
# ====================================================================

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
        f"EMAIL_FEATURES={EMAIL_FEATURES_ENABLED}, AUTH=ENABLED)..."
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
    description="Zero-cost cloud worker and secured live dashboard.",
    version="2.3.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url=None,
)

STATIC_DIR = Path("static").resolve()
STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
_jinja_env = Environment(loader=FileSystemLoader("templates"), autoescape=True)


# ====================================================================
# Security & Authentication Middleware
# ====================================================================

PUBLIC_PATHS = {"/health", "/login"}


@app.middleware("http")
async def auth_and_security_middleware(request: Request, call_next):
    """Enforce session authentication on all protected routes and attach hardened security headers."""
    path = request.url.path

    if path not in PUBLIC_PATHS:
        token = request.cookies.get(SESSION_COOKIE_NAME)
        user = verify_session_token(token)
        if not user:
            # Browser HTML navigation -> redirect cleanly to /login
            accept = request.headers.get("accept", "")
            if request.method == "GET" and ("text/html" in accept or path == "/"):
                response = RedirectResponse(url="/login", status_code=303)
            else:
                response = JSONResponse(
                    status_code=401,
                    content={"detail": "Authentication required. Please sign in at /login."},
                )
            _apply_security_headers(response)
            return response

    response = await call_next(request)
    _apply_security_headers(response)
    return response


def _apply_security_headers(response) -> None:
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
    response.headers["Cache-Control"] = "no-store"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; frame-src 'self'; frame-ancestors 'none'; base-uri 'self';"
    )


# ====================================================================
# Auth Routes (/login, /logout)
# ====================================================================

def _render_login_html(csrf_token: str, error_msg: str = "") -> str:
    err_block = (
        f'<div class="error-box">{html_lib.escape(error_msg)}</div>' if error_msg else ""
    )
    return f"""<!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Sign In — Job Application Agent</title>
        <style>
            * {{ box-sizing: border-box; margin: 0; padding: 0; }}
            body {{
                font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
                background: linear-gradient(135deg, #0f172a 0%, #1e3a8a 100%);
                min-height: 100vh;
                display: flex;
                align-items: center;
                justify-content: center;
                padding: 20px;
                color: #0f172a;
            }}
            .login-card {{
                width: 100%;
                max-width: 400px;
                background: #ffffff;
                border-radius: 14px;
                padding: 32px 28px;
                box-shadow: 0 20px 45px rgba(0, 0, 0, 0.3);
            }}
            .badge {{
                display: inline-block;
                background: #dbeafe;
                color: #1e40af;
                font-size: 12px;
                font-weight: 700;
                padding: 4px 10px;
                border-radius: 999px;
                margin-bottom: 12px;
                letter-spacing: 0.4px;
            }}
            h1 {{ font-size: 22px; color: #0f172a; margin-bottom: 6px; }}
            p.sub {{ font-size: 13.5px; color: #64748b; margin-bottom: 22px; }}
            label {{ display: block; font-size: 13px; font-weight: 600; color: #334155; margin-bottom: 6px; }}
            input[type="text"], input[type="password"] {{
                width: 100%;
                padding: 11px 12px;
                border: 1px solid #cbd5e1;
                border-radius: 8px;
                font-size: 14px;
                margin-bottom: 16px;
                outline: none;
            }}
            input:focus {{ border-color: #2563eb; box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.15); }}
            button {{
                width: 100%;
                background: #2563eb;
                color: #ffffff;
                border: none;
                padding: 12px;
                border-radius: 8px;
                font-size: 15px;
                font-weight: 600;
                cursor: pointer;
            }}
            button:hover {{ background: #1d4ed8; }}
            .error-box {{
                background: #fee2e2;
                color: #991b1b;
                border: 1px solid #fecaca;
                padding: 10px 12px;
                border-radius: 8px;
                font-size: 13px;
                margin-bottom: 16px;
            }}
            .footer-note {{
                margin-top: 18px;
                font-size: 12px;
                color: #94a3b8;
                text-align: center;
            }}
        </style>
    </head>
    <body>
        <div class="login-card">
            <div class="badge">PROTECTED WORKSPACE</div>
            <h1>Job Agent Sign In</h1>
            <p class="sub">Enter your credentials to access tailored resumes and job tracker.</p>
            {err_block}
            <form method="post" action="/login" autocomplete="off">
                <input type="hidden" name="csrf_token" value="{csrf_token}">
                <label for="username">Username</label>
                <input id="username" name="username" type="text" required autofocus placeholder="ragil">
                <label for="password">Password</label>
                <input id="password" name="password" type="password" required placeholder="Enter your dashboard password">
                <button type="submit">Sign In Securely</button>
            </form>
            <div class="footer-note">HMAC-SHA256 Signed Session &bull; Brute-Force Protected</div>
        </div>
    </body>
    </html>"""


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    """Render secure login page with fresh CSRF token."""
    if verify_session_token(request.cookies.get(SESSION_COOKIE_NAME)):
        return RedirectResponse(url="/", status_code=303)
    csrf_token = secrets.token_urlsafe(32)
    resp = HTMLResponse(content=_render_login_html(csrf_token))
    resp.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        httponly=True,
        samesite="lax",
        secure=_is_https(request),
        max_age=1800,
    )
    return resp


@app.post("/login")
async def login_submit(request: Request):
    """Validate CSRF token, rate limits, and credentials; issue signed HttpOnly session cookie."""
    ip = _get_client_ip(request)
    if _is_ip_locked(ip):
        csrf_token = secrets.token_urlsafe(32)
        resp = HTMLResponse(
            content=_render_login_html(csrf_token, "Too many failed attempts. Locked for 15 minutes."),
            status_code=429,
        )
        resp.set_cookie(CSRF_COOKIE_NAME, csrf_token, httponly=True, samesite="lax", secure=_is_https(request), max_age=1800)
        return resp

    raw_body = (await request.body()).decode("utf-8", errors="ignore")
    form = parse_qs(raw_body)
    username = (form.get("username", [""])[0]).strip()
    password = form.get("password", [""])[0]
    form_csrf = form.get("csrf_token", [""])[0]
    cookie_csrf = request.cookies.get(CSRF_COOKIE_NAME, "")

    if not cookie_csrf or not form_csrf or not hmac.compare_digest(form_csrf, cookie_csrf):
        csrf_token = secrets.token_urlsafe(32)
        resp = HTMLResponse(
            content=_render_login_html(csrf_token, "Session expired or invalid security token. Please try again."),
            status_code=403,
        )
        resp.set_cookie(CSRF_COOKIE_NAME, csrf_token, httponly=True, samesite="lax", secure=_is_https(request), max_age=1800)
        return resp

    if not verify_credentials(username, password):
        remaining = _record_failed_login(ip)
        logger.warning(f"Failed login attempt from IP={ip} for user='{username}'. Remaining attempts: {remaining}")
        csrf_token = secrets.token_urlsafe(32)
        msg = (
            f"Invalid username or password. ({remaining} attempt(s) left before 15m lockout.)"
            if remaining > 0
            else "Too many failed attempts. Locked for 15 minutes."
        )
        resp = HTMLResponse(content=_render_login_html(csrf_token, msg), status_code=401 if remaining > 0 else 429)
        resp.set_cookie(CSRF_COOKIE_NAME, csrf_token, httponly=True, samesite="lax", secure=_is_https(request), max_age=1800)
        return resp

    _clear_failed_logins(ip)
    token = create_session_token(username)
    resp = RedirectResponse(url="/", status_code=303)
    resp.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=_is_https(request),
        max_age=SESSION_TTL_SECONDS,
    )
    resp.delete_cookie(CSRF_COOKIE_NAME)
    logger.info(f"Authenticated session created for '{username}' from IP={ip}.")
    return resp


@app.post("/logout")
def logout():
    """Clear session cookie and return to login screen."""
    resp = RedirectResponse(url="/login", status_code=303)
    resp.delete_cookie(SESSION_COOKIE_NAME)
    return resp


# ====================================================================
# Request Schemas
# ====================================================================

class ApplyRequest(BaseModel):
    job_url: str
    send_cold_email: bool = False
    cold_email_mode: str = "preview"
    target_recruiter_email: Optional[str] = None


class ColdEmailRequest(BaseModel):
    company_name: str
    role_title: str
    job_url: Optional[str] = None
    target_email: Optional[str] = None
    pdf_path: Optional[str] = None
    mode: str = "preview"


class StatusUpdateRequest(BaseModel):
    company: str
    status: str


class CustomOutreachRequest(BaseModel):
    company: str
    role: str = "Data Analyst / AI Automation Engineer"


class TailorUrlRequest(BaseModel):
    job_url: str = ""
    raw_jd_text: Optional[str] = ""
    company_name: Optional[str] = ""
    role_title: Optional[str] = ""


class JobNoteRequest(BaseModel):
    key: str
    note: str = ""
    followup_date: str = ""


class ProfileUpdateRequest(BaseModel):
    email: Optional[str] = None
    phone: Optional[str] = None
    location: Optional[str] = None
    notice_period: Optional[str] = None
    expected_ctc: Optional[str] = None
    portfolio: Optional[str] = None


# ====================================================================
# Health & Protected Endpoints
# ====================================================================

@app.get("/health")
def health_check():
    """Minimal public health probe for Render & UptimeRobot (exposes no sensitive data)."""
    return {"status": "healthy"}


@app.get("/download/{filename}")
def download_pdf(filename: str, inline: int = 0):
    """Download or inline-preview a generated 1-page ATS PDF resume directly from the dashboard."""
    safe_name = os.path.basename(filename)
    if not safe_name.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files can be downloaded.")
    target = (OUTPUT_DIR / safe_name).resolve()
    if not str(target).startswith(str(OUTPUT_DIR)) or not target.exists():
        raise HTTPException(status_code=404, detail="Tailored PDF not found.")
    if inline == 1:
        return FileResponse(
            path=str(target),
            media_type="application/pdf",
            headers={"Content-Disposition": f'inline; filename="{safe_name}"'},
        )
    return FileResponse(path=str(target), media_type="application/pdf", filename=safe_name)


@app.get("/api/profile")
def api_get_profile():
    """Return candidate basics and verified experience from master_profile.json."""
    profile_path = Path("master_profile.json")
    if not profile_path.exists():
        raise HTTPException(status_code=404, detail="master_profile.json not found.")
    import json
    data = json.loads(profile_path.read_text(encoding="utf-8"))
    return {
        "basics": data.get("basics", {}),
        "experience": data.get("experience", []),
    }


@app.get("/download-sheet")
def download_sheet():
    """Download the live applications tracker sheet (.csv) for Excel / Google Sheets."""
    csv_path = Path(LOCAL_FALLBACK_FILE).resolve()
    if not csv_path.exists():
        get_sheets_manager()
    if not csv_path.exists():
        raise HTTPException(status_code=404, detail="Tracker CSV sheet not found.")
    return FileResponse(path=str(csv_path), media_type="text/csv", filename="applications_tracker.csv")


@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request, notice: str = ""):
    """Protected v2 Job Command Center frontend."""
    notice_map = {
        "discover_started": "Live v2 job discovery, 1-page ATS PDFs & Outreach Packs started in the background! Refresh in ~30 seconds to see new matches.",
        "scan_started": "Inbox scan started in the background.",
    }
    template = _jinja_env.get_template("dashboard.html")
    return HTMLResponse(content=template.render(notice_text=notice_map.get(notice, "")))


def _is_within_experience_band(role: str, job_url: str) -> bool:
    """Ensure only jobs matching candidate's ~2.3-year experience (0-3 yrs) & real URLs appear in frontend."""
    if not (job_url or "").startswith("http"):
        return False
    role_l = (role or "").lower()
    out_of_band = [
        "senior", "sr.", "sr ", "staff", "principal", "director", "vp ",
        "head of", "manager", "supervisor", "lead", "architect", "evergreen",
        "mis ", "mis analyst", "mis executive", "data entry", "back office", "bpo",
    ]
    return not any(bad in role_l for bad in out_of_band)


@app.get("/api/jobs")
def api_list_jobs():
    """Return tracked jobs strictly within candidate's 0-3 yr experience band, deduplicated by URL."""
    sheets_mgr = get_sheets_manager()
    tracked = sheets_mgr.get_tracked_companies()
    enriched = []
    seen_urls = set()
    for t in reversed(tracked):
        job_url = t.get("job_url", "").strip()
        role = t.get("role", "").strip()
        status_val = t.get("status", "").strip()
        is_custom = "custom tailored" in status_val.lower()
        if not is_custom and not _is_within_experience_band(role, job_url):
            continue
        url_key = (job_url or f"{t.get('company', '')}::{role}").lower()
        if url_key in seen_urls:
            continue
        seen_urls.add(url_key)

        pdf_raw = t.get("pdf_path", "")
        pdf_name = os.path.basename(pdf_raw) if pdf_raw else ""
        safe_company = re.sub(r"[^\w\s-]", "", t.get("company", "")).strip().replace(" ", "_")
        safe_role = re.sub(r"[^\w\s-]", "", role).strip().replace(" ", "_")
        pack_name = f"Pack_{safe_company}_{safe_role}.md"
        enriched.append({
            "application_id": t.get("application_id", ""),
            "company": t.get("company", ""),
            "role": role,
            "status": t.get("status", ""),
            "job_url": job_url,
            "match_score": t.get("match_score", ""),
            "pdf_filename": pdf_name,
            "pdf_exists": bool(pdf_name and (OUTPUT_DIR / pdf_name).exists()),
            "pack_filename": pack_name,
            "pack_exists": (OUTPUT_DIR / pack_name).exists(),
        })
    return {"jobs": enriched}


@app.get("/api/pack/{filename}")
def api_get_pack(filename: str):
    """Return structured Outreach & Next-Level Study Pack for the interactive drawer UI."""
    import json
    safe_name = os.path.basename(filename)
    if not safe_name.startswith("Pack_") or not safe_name.endswith(".md"):
        raise HTTPException(status_code=400, detail="Invalid outreach pack filename.")
    target = (OUTPUT_DIR / safe_name).resolve()
    if not str(target).startswith(str(OUTPUT_DIR)) or not target.exists():
        raise HTTPException(status_code=404, detail="Outreach pack not found.")

    # Prefer rich companion JSON when present
    json_target = target.with_suffix(".json")
    if json_target.exists():
        try:
            return json.loads(json_target.read_text(encoding="utf-8"))
        except Exception:
            pass

    text = target.read_text(encoding="utf-8")
    code_blocks = re.findall(r"```text\s*(.*?)\s*```", text, flags=re.DOTALL)
    linkedin_dm = code_blocks[0].strip() if len(code_blocks) >= 1 else ""
    cover_letter = code_blocks[1].strip() if len(code_blocks) >= 2 else ""

    prep_points = []
    if "## 3. Targeted Interview Prep Talking Points" in text:
        prep_section = text.split("## 3. Targeted Interview Prep Talking Points", 1)[1]
        for line in prep_section.splitlines():
            line = line.strip()
            if line.startswith("- "):
                prep_points.append(line[2:].strip())

    hr_emails = []
    m_emails = re.search(r"\*\*HR / Recruiting Emails[^:]*:\*\*\s*`([^`]+)`", text)
    if m_emails and "not publicly" not in m_emails.group(1).lower():
        hr_emails = [e.strip() for e in m_emails.group(1).split(",") if "@" in e]

    def _extract_url(label: str) -> str:
        m = re.search(rf"\*\*{re.escape(label)}:\*\*\s*(https?://\S+)", text)
        return m.group(1).strip() if m else ""

    return {
        "hr_emails": hr_emails,
        "linkedin_recruiters_url": _extract_url("LinkedIn Recruiters & HR"),
        "linkedin_hiring_mgr_url": _extract_url("LinkedIn Hiring Managers"),
        "google_xray_url": _extract_url("Google LinkedIn X-Ray"),
        "linkedin_dm": linkedin_dm,
        "cover_letter": cover_letter,
        "prep_points": prep_points,
    }


@app.post("/api/status")
def api_update_status(payload: StatusUpdateRequest):
    """Update a job's application stage directly from the dashboard dropdown."""
    sheets_mgr = get_sheets_manager()
    updated = sheets_mgr.update_application_status(
        company_or_role=payload.company,
        new_status=payload.status,
    )
    return {"updated": updated, "company": payload.company, "status": payload.status}


def _build_linkedin_outreach_card(company: str, role: str, job_url: str = "", score: str = "", pack_data: Optional[dict] = None) -> dict:
    """Build a complete LinkedIn Hiring Team outreach card (Recruiters, Hiring Managers, Referrals, X-Ray, DMs)."""
    from urllib.parse import quote_plus
    from outreach_pack import discover_hr_and_linkedin_targets

    clean_co = re.sub(r"\([^)]*\)", "", company).strip() or company
    co_q = quote_plus(clean_co)
    role_short = " ".join(re.findall(r"[A-Za-z]+", role)[:3]) or "Analytics"
    role_q = quote_plus(role_short)

    if pack_data:
        hr_emails = pack_data.get("hr_emails", [])
        li_rec = pack_data.get("linkedin_recruiters_url", "")
        li_hm = pack_data.get("linkedin_hiring_mgr_url", "")
        xray = pack_data.get("google_xray_url", "")
        dm = pack_data.get("linkedin_dm", "")
    else:
        hr = discover_hr_and_linkedin_targets(company, role, job_url or f"https://{re.sub(r'[^a-z0-9]', '', clean_co.lower())}.com")
        hr_emails = hr["hr_emails"]
        li_rec = hr["linkedin_recruiters_url"]
        li_hm = hr["linkedin_hiring_mgr_url"]
        xray = hr["google_xray_url"]
        dm = (
            f"Hi! I'm Ragil (2+ yrs in Python, SQL, Power BI & AI Automation at DAC Developers & Neuberg Diagnostics). "
            f"I'm very interested in {role} roles at {clean_co} — cut turnaround 20% & lifted efficiency 25% with AI/analytics. "
            f"Would love to connect! https://ragil-portfolio-site.vercel.app/"
        )

    li_peers = f"https://www.linkedin.com/search/results/people/?keywords={co_q}+{role_q}+OR+Data+Analyst+OR+AI+Engineer"
    connection_note = (
        f"Hi! I'm Ragil — AI Automation & Data Analyst (Python, SQL, Power BI, LangGraph). "
        f"Applying for {role} at {clean_co} and would love to connect with the team!"
    )[:295]
    referral_dm = (
        f"Hi! I noticed you work on the data/tech team at {clean_co}. I have 2+ yrs building SQL/Power BI analytics "
        f"and Python/AI automation pipelines (cut turnaround 20%, lifted efficiency 25%). "
        f"I'm applying for {role} — would you be open to sharing a quick tip or referral? Portfolio: https://ragil-portfolio-site.vercel.app/"
    )

    return {
        "company": company,
        "role": role,
        "job_url": job_url,
        "match_score": score,
        "hr_emails": hr_emails,
        "linkedin_recruiters_url": li_rec or f"https://www.linkedin.com/search/results/people/?keywords={co_q}+recruiter+OR+talent+acquisition+OR+HR",
        "linkedin_hiring_mgr_url": li_hm or f"https://www.linkedin.com/search/results/people/?keywords={co_q}+{role_q}+manager+OR+director",
        "linkedin_peers_url": li_peers,
        "google_xray_url": xray or f"https://www.google.com/search?q=site%3Alinkedin.com%2Fin+%22{co_q}%22+(%22Recruiter%22+OR+%22Talent+Acquisition%22+OR+%22HR%22)",
        "connection_note": connection_note,
        "linkedin_dm": dm,
        "referral_dm": referral_dm,
    }


@app.get("/api/outreach-hub")
def api_outreach_hub():
    """Return LinkedIn Hiring Team outreach cards for all tracked 0-3 yr companies."""
    import json
    sheets_mgr = get_sheets_manager()
    tracked = sheets_mgr.get_tracked_companies()
    cards = []
    seen_companies = set()

    for t in reversed(tracked):
        company = t.get("company", "").strip()
        role = t.get("role", "").strip()
        job_url = t.get("job_url", "").strip()
        if not company or not _is_within_experience_band(role, job_url):
            continue
        if company.lower() in seen_companies:
            continue
        seen_companies.add(company.lower())

        safe_co = re.sub(r"[^\w\s-]", "", company).strip().replace(" ", "_")
        safe_role = re.sub(r"[^\w\s-]", "", role).strip().replace(" ", "_")
        json_path = OUTPUT_DIR / f"Pack_{safe_co}_{safe_role}.json"
        pack_data = None
        if json_path.exists():
            try:
                pack_data = json.loads(json_path.read_text(encoding="utf-8"))
            except Exception:
                pack_data = None

        cards.append(_build_linkedin_outreach_card(company, role, job_url, t.get("match_score", ""), pack_data))

    return {"cards": cards}


@app.post("/api/outreach-custom")
def api_outreach_custom(payload: CustomOutreachRequest):
    """Instantly generate a LinkedIn Hiring Team outreach card for ANY company the user enters."""
    company = payload.company.strip()
    role = payload.role.strip() or "Data Analyst / AI Automation Engineer"
    if not company:
        raise HTTPException(status_code=400, detail="Company name is required.")
    card = _build_linkedin_outreach_card(company, role)
    return {"card": card}


NOTES_FILE = OUTPUT_DIR / "job_notes.json"


def _load_notes() -> dict:
    import json
    if not NOTES_FILE.exists():
        return {}
    try:
        return json.loads(NOTES_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


@app.get("/api/notes")
def api_get_notes():
    """Return all saved per-job private notes and follow-up dates."""
    return {"notes": _load_notes()}


@app.post("/api/notes")
def api_save_note(payload: JobNoteRequest):
    """Persist a private note and optional follow-up date for a tracked job."""
    import json
    notes = _load_notes()
    notes[payload.key.strip()] = {
        "note": payload.note.strip(),
        "followup_date": payload.followup_date.strip(),
        "updated_at": datetime.now().isoformat(),
    }
    NOTES_FILE.write_text(json.dumps(notes, indent=2), encoding="utf-8")
    return {"saved": True, "key": payload.key, "entry": notes[payload.key.strip()]}


@app.post("/api/profile")
def api_update_profile(payload: ProfileUpdateRequest):
    """Safely update editable candidate basics in master_profile.json (experience stays locked)."""
    import json
    profile_path = Path("master_profile.json")
    if not profile_path.exists():
        raise HTTPException(status_code=404, detail="master_profile.json not found.")
    data = json.loads(profile_path.read_text(encoding="utf-8"))
    basics = data.setdefault("basics", {})
    for field in ("email", "phone", "location", "notice_period", "expected_ctc", "portfolio"):
        val = getattr(payload, field)
        if val is not None and val.strip():
            basics[field] = val.strip()
    profile_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return {"saved": True, "basics": basics}


@app.get("/api/analytics")
def api_get_analytics():
    """Compute live application funnel, ATS score distribution, and role-track mix."""
    sheets_mgr = get_sheets_manager()
    tracked = sheets_mgr.get_tracked_companies()
    seen = set()
    valid = []
    for t in reversed(tracked):
        url = t.get("job_url", "").strip()
        role = t.get("role", "").strip()
        if not _is_within_experience_band(role, url):
            continue
        if url.lower() in seen:
            continue
        seen.add(url.lower())
        valid.append(t)

    funnel = {"ready": 0, "applied": 0, "interview": 0, "offer": 0, "rejected": 0}
    tracks = {"AI & Automation": 0, "Data & BI Analytics": 0, "Implementation & Solutions": 0, "Healthcare & Clinical": 0}
    scores = {"90+": 0, "80-89": 0, "<80": 0}

    for j in valid:
        st = (j.get("status") or "").lower()
        if "offer" in st:
            funnel["offer"] += 1
        elif "rejected" in st:
            funnel["rejected"] += 1
        elif "interview" in st or "assessment" in st:
            funnel["interview"] += 1
        elif "applied" in st:
            funnel["applied"] += 1
        else:
            funnel["ready"] += 1

        blob = f"{j.get('company', '')} {j.get('role', '')}".lower()
        if any(k in blob for k in ["implementation", "solutions", "onboarding", "integration"]):
            tracks["Implementation & Solutions"] += 1
        elif any(k in blob for k in ["ai", "ml", "automation", "vision", "llm", "agent"]):
            tracks["AI & Automation"] += 1
        elif any(k in blob for k in ["health", "clinical", "optum", "athena", "philips", "citiustech", "oscar", "included"]):
            tracks["Healthcare & Clinical"] += 1
        else:
            tracks["Data & BI Analytics"] += 1

        sc = int(j.get("match_score") or 85)
        if sc >= 90:
            scores["90+"] += 1
        elif sc >= 80:
            scores["80-89"] += 1
        else:
            scores["<80"] += 1

    return {
        "total": len(valid),
        "funnel": funnel,
        "tracks": tracks,
        "scores": scores,
    }


@app.post("/api/tailor-url")
async def api_tailor_url(payload: TailorUrlRequest):
    """On-demand Quick-Tailor: scrape any pasted job URL OR tailor directly from pasted JD text."""
    from urllib.parse import urlparse
    from outreach_pack import generate_outreach_pack

    url = (payload.job_url or "").strip()
    raw_jd = (payload.raw_jd_text or "").strip()

    # Auto-add https:// if user sent a bare domain like company.com/jobs/123
    if url and " " not in url and "." in url and not url.startswith(("http://", "https://")):
        url = "https://" + url

    # If user pasted raw JD text into job_url field directly, treat it as raw_jd
    if url and not url.startswith(("http://", "https://")) and not raw_jd:
        raw_jd = url
        url = ""

    if not url and not raw_jd:
        raise HTTPException(status_code=400, detail="Please paste a job URL or a Job Description.")

    if raw_jd:
        jd_text = raw_jd[:12000]
    else:
        scraped = await scrape_jd_node({"job_url": url})
        jd_text = scraped.get("jd_text", "") or f"Job posting at {url}"

    # Infer company & role if user left them blank
    company = (payload.company_name or "").strip()
    if not company:
        if url:
            host = urlparse(url).netloc.replace("www.", "").replace("careers.", "").replace("jobs.", "")
            company = host.split(".")[0].replace("-", " ").title() or "Target Company"
        else:
            cm = re.search(r"(?:at|join|company[:\s]+)\s*([A-Z][a-zA-Z0-9& ]{2,28})", jd_text)
            company = cm.group(1).strip() if cm else "Custom Target"

    role = (payload.role_title or "").strip()
    if not role:
        lines = [ln.strip() for ln in jd_text.splitlines() if 4 <= len(ln.strip()) <= 75]
        role = "Data & AI Automation Analyst"
        for ln in lines[:15]:
            if any(k in ln.lower() for k in ["engineer", "analyst", "developer", "scientist", "implementation", "solutions", "automation", "data", "ai", "ml", "specialist"]):
                role = ln
                break

    tailored = tailor_resume_node({
        "job_url": url or f"custom://{company.lower().replace(' ', '-')}",
        "company_name": company,
        "role_title": role,
        "jd_text": jd_text,
    })
    pdf_res = await generate_pdf_node(tailored)
    pdf_path = pdf_res.get("pdf_path", "")

    pack = generate_outreach_pack(
        company_name=tailored.get("company_name", company),
        role_title=tailored.get("role_title", role),
        job_url=url,
        jd_text=jd_text,
        tailored_resume=tailored.get("tailored_resume", {}),
        master_profile=tailored.get("master_profile", {}),
        match_score=tailored.get("match_score", 88),
        pdf_path=pdf_path,
    )

    sheets_mgr = get_sheets_manager()
    app_id = sheets_mgr.log_new_application(
        company=tailored.get("company_name", company),
        role=tailored.get("role_title", role),
        job_url=url or f"https://www.google.com/search?q={company.replace(' ', '+')}+{role.replace(' ', '+')}",
        match_score=tailored.get("match_score", 88),
        missing_skills=tailored.get("missing_critical_skills", []),
        pdf_path=pdf_path,
        status="Custom Tailored - Ready",
    )

    return {
        "app_id": app_id,
        "company": tailored.get("company_name", company),
        "role": tailored.get("role_title", role),
        "match_score": tailored.get("match_score", 88),
        "pdf_filename": os.path.basename(pdf_path),
        "pack_filename": pack["pack_filename"],
        "job_url": url,
    }


@app.post("/discover-jobs")
async def trigger_discover_jobs(request: Request, background_tasks: BackgroundTasks, limit: int = 5):
    """Trigger immediate v2 live job discovery + 1-page ATS PDFs + Outreach Packs in background."""
    background_tasks.add_task(run_daily_v2, limit)
    if "text/html" in request.headers.get("accept", ""):
        return RedirectResponse(url="/?notice=discover_started", status_code=303)
    return {
        "status": "Live v2 job discovery, 1-page PDFs & outreach packs started in background",
        "max_jobs": limit,
        "priority": "Priority #1 Healthcare + India + Global Remote",
    }


@app.post("/trigger-scan")
def trigger_scan(request: Request, background_tasks: BackgroundTasks):
    """Manual webhook trigger to scan Gmail (requires EMAIL_FEATURES_ENABLED=true)."""
    if not EMAIL_FEATURES_ENABLED:
        return {"status": "Skipped — EMAIL_FEATURES_ENABLED is currently false"}
    background_tasks.add_task(run_email_tracker, False)
    if "text/html" in request.headers.get("accept", ""):
        return RedirectResponse(url="/?notice=scan_started", status_code=303)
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
    logger.info(f"Starting Secured Cloud Runner on {HOST}:{PORT}")
    uvicorn.run("scheduler:app", host=HOST, port=PORT, reload=False)
