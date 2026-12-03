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
    version="2.2.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url=None,
)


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
        "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'self';"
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


# ====================================================================
# Health & Protected Endpoints
# ====================================================================

@app.get("/health")
def health_check():
    """Minimal public health probe for Render & UptimeRobot (exposes no sensitive data)."""
    return {"status": "healthy"}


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
        get_sheets_manager()
    if not csv_path.exists():
        raise HTTPException(status_code=404, detail="Tracker CSV sheet not found.")
    return FileResponse(path=str(csv_path), media_type="text/csv", filename="applications_tracker.csv")


@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request, notice: str = ""):
    """Protected live web dashboard of discovered jobs, tailored 1-page PDFs, and CSV tracker export."""
    sheets_mgr = get_sheets_manager()
    tracked = sheets_mgr.get_tracked_companies()

    notice_map = {
        "discover_started": "Live job discovery & 1-page ATS resume tailoring started in the background! Refresh this page in ~30 seconds to see the new jobs and Download PDF links.",
        "scan_started": "Inbox scan started in the background.",
    }
    notice_html = (
        f'<div style="background:#ecfdf5; color:#065f46; border:1px solid #a7f3d0; padding:12px 16px; border-radius:8px; margin-bottom:16px; font-size:13.5px; font-weight:500;">'
        f'{html_lib.escape(notice_map.get(notice, ""))}</div>'
        if notice in notice_map
        else ""
    )

    rows = []
    for t in reversed(tracked):
        pdf_raw = t.get("pdf_path", "")
        pdf_name = os.path.basename(pdf_raw) if pdf_raw else ""
        safe_pdf = html_lib.escape(pdf_name)
        pdf_link = (
            f'<a href="/download/{safe_pdf}" style="color: #059669; font-weight: 600; text-decoration: none;">Download PDF</a>'
            if pdf_name and (OUTPUT_DIR / pdf_name).exists()
            else '<span style="color: #94a3b8;">—</span>'
        )
        job_url = t.get("job_url", "")
        safe_url = html_lib.escape(job_url)
        apply_link = (
            f'<a href="{safe_url}" target="_blank" rel="noopener noreferrer" style="color: #2563eb; font-weight: 600; text-decoration: none;">Apply Now &rarr;</a>'
            if job_url.startswith("http")
            else '<span style="color: #64748b;">Local Test</span>'
        )
        rows.append(
            f"""<tr>
                <td style="padding: 10px; border-bottom: 1px solid #e2e8f0;"><b>{html_lib.escape(t.get('company', ''))}</b></td>
                <td style="padding: 10px; border-bottom: 1px solid #e2e8f0;">{html_lib.escape(t.get('role', ''))}</td>
                <td style="padding: 10px; border-bottom: 1px solid #e2e8f0;"><span style="background-color: #dbeafe; color: #1e40af; padding: 4px 8px; border-radius: 4px; font-weight: 600; font-size: 12px;">{html_lib.escape(t.get('status', ''))}</span></td>
                <td style="padding: 10px; border-bottom: 1px solid #e2e8f0;">{pdf_link}</td>
                <td style="padding: 10px; border-bottom: 1px solid #e2e8f0;">{apply_link}</td>
            </tr>"""
        )

    rows_html = "".join(rows) if rows else (
        "<tr><td colspan='5' style='padding: 20px; text-align: center; color: #64748b;'>"
        "No jobs recorded yet. Click 'Discover Live Jobs Now' above to start.</td></tr>"
    )

    email_btn = (
        """<form action="/trigger-scan" method="post" style="display:inline;">
               <button type="submit" style="background: #475569;">Scan Inbox Now</button>
           </form>"""
        if EMAIL_FEATURES_ENABLED
        else ""
    )

    mode_badge = (
        f"Secured Session &bull; Auto-Discover Every {DISCOVER_INTERVAL_SECONDS // 3600}h &bull; "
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
            .top-bar {{ display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; margin-bottom: 8px; }}
            h1 {{ font-size: 24px; margin: 0; color: #1e3a8a; }}
            .status-badge {{ display: inline-block; background: #dcfce7; color: #166534; padding: 4px 12px; border-radius: 9999px; font-size: 13px; font-weight: 600; margin-bottom: 20px; }}
            table {{ width: 100%; border-collapse: collapse; text-align: left; font-size: 14px; margin-top: 12px; }}
            th {{ background: #f1f5f9; padding: 10px; color: #475569; font-weight: 600; }}
            .actions {{ margin-top: 0; margin-bottom: 18px; display: flex; flex-wrap: wrap; gap: 12px; }}
            button, .btn {{ background: #2563eb; color: white; border: none; padding: 10px 18px; border-radius: 6px; font-weight: 600; cursor: pointer; text-decoration: none; font-size: 14px; display: inline-block; }}
            button:hover, .btn:hover {{ opacity: 0.92; }}
            .logout-btn {{ background: #dc2626; padding: 8px 14px; font-size: 13px; }}
        </style>
    </head>
    <body>
        <div class="card">
            <div class="top-bar">
                <h1>Autonomous Job Application &amp; Tailored Resume Agent</h1>
                <form action="/logout" method="post" style="margin:0;">
                    <button type="submit" class="logout-btn">Sign Out</button>
                </form>
            </div>
            <div class="status-badge">{mode_badge}</div>
            {notice_html}

            <div class="actions">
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
async def trigger_discover_jobs(request: Request, background_tasks: BackgroundTasks, limit: int = 5):
    """Trigger immediate live job discovery + 1-page ATS resume generation in background."""
    background_tasks.add_task(run_auto_discovery_cycle, limit)
    if "text/html" in request.headers.get("accept", ""):
        return RedirectResponse(url="/?notice=discover_started", status_code=303)
    return {
        "status": "Live job discovery & resume tailoring started in background",
        "max_jobs": limit,
        "priority": "Priority #1 Healthcare + Cross-Industry",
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
