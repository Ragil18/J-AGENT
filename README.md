# J-Agent v2 — Autonomous Job Discovery, ATS Resume & Outreach Command Center

A **100% free (\$0/month)** automated job-hunting system built with **Python 3.12**, **Google Gemini 2.5 Flash**, **Playwright**, **FastAPI**, and **GitHub Actions**.

Targeting **Priority #1: Healthcare & HealthTech** plus **Cross-Industry (PropTech, FinTech, AI, Data & BI)** across **India (Chennai, Bengaluru, Hyderabad, Pune, Mumbai, Remote India)** and **Global Remote**.

---

## Core v2 Capabilities

1. **Live India + Global Remote Job Scout (`job_finder.py`):** Queries free public ATS boards (Greenhouse, Lever, Remotive) and ranks matches: **P1 Healthcare** → **P2 India Tech/FinTech/SaaS** → **P3 Global Remote**.
2. **Smart Experience & Location Filter (`apply_agent.py`):** Automatically rejects roles requiring `> 4 years` experience, executive/principal titles, or US-only/security-clearance restrictions.
3. **Zero-Fabrication Tailoring + 2-Pass Fact-Checker:** Uses Gemini structured output grounded strictly in `master_profile.json`, then programmatically verifies all companies, dates, and skills against `master_profile.json`.
4. **Auto-Scaled 1-Page ATS PDFs:** Measures Playwright rendered height and applies compact single-page scaling so every resume exports as a crisp 1-page single-column ATS PDF.
5. **Outreach & Prep Pack Generator (`outreach_pack.py`):** For every matched job, creates a ready-to-copy **LinkedIn Recruiter DM**, **Short Cover Letter (<180 words)**, and **4 Targeted Interview Prep Talking Points**.
6. **Hardened v2 Web Command Center (`scheduler.py` + `templates/dashboard.html`):**
   - Protected by a fail-closed `/login` page with **HMAC-SHA256 signed HttpOnly cookies**, **CSRF tokens**, **5-attempt/15-min IP brute-force lockout**, and strict security headers (`CSP`, `X-Frame-Options: DENY`).
   - Live KPI cards, search & filter pills, inline application stage updates, 1-click **PDF Download**, **Sheet (.csv) Download**, and interactive **DM & Cover Letter Modal**.
7. **Zero-Maintenance GitHub Actions Daily Automation (`.github/workflows/autopilot.yml`):**
   - Runs automatically every morning at **9:30 AM IST** (`$0` cost).
   - Auto-commits updated `applications_tracker.csv` back to the repo (zero cross-day duplicates).
   - Opens a **Daily GitHub Issue Digest** with clickable Apply links and copy-paste LinkedIn DMs.
   - Uploads all generated 1-page PDFs & Outreach Packs as a downloadable ZIP Artifact.
8. **Optional Email Automation (Disabled by Default):** `cold_email_agent.py` (with DNS/MX verification + anti-duplicate ledger) and `email_tracker.py` (Zero-OAuth Gmail IMAP) can be enabled anytime by setting `EMAIL_FEATURES_ENABLED=true` + `SMTP_USER` / `SMTP_PASSWORD`.

---

## Architecture Flow

```mermaid
flowchart TD
    A["Daily Trigger (9:30 AM IST GitHub Actions or Render)"] --> B["Live Job Scout (job_finder.py) - India + Global Remote"]
    B --> C["Deduplicate Against Master applications_tracker.csv"]
    C --> D["Playwright Live JD Scraper + Hard-Constraint Filter (0-4 yrs)"]
    D --> E["Gemini 2.5 Flash Tailor + 2-Pass Anti-Hallucination Check"]
    E --> F{"ATS Score >= 65%?"}
    F -- "No" --> G["Skip Job"]
    F -- "Yes" --> H["Export 1-Page ATS PDF + LinkedIn DM / Cover Letter / Prep Pack"]
    H --> I["Auto-Commit applications_tracker.csv + Post Daily GitHub Issue"]
    H --> J["Secured v2 Web Command Center (/login -> Dashboard)"]
```

---

## Project Structure

```text
├── .github/workflows/autopilot.yml   # Daily 9:30 AM IST GitHub Actions runner
├── job_finder.py                     # Live India + Global Remote ATS job scout
├── apply_agent.py                    # Scraping, constraints, Gemini tailoring, 1-page PDF
├── outreach_pack.py                  # LinkedIn DM, Cover Letter & Interview Prep generator
├── run_v2_daily.py                   # v2 daily pipeline & daily_digest.md builder
├── scheduler.py                      # Hardened FastAPI server + /login auth + v2 APIs
├── templates/dashboard.html          # J-Agent v2 Command Center frontend
├── static/dashboard.css              # Command Center styling
├── static/dashboard.js               # Search, filters, inline stage sync & pack modal
├── sheets_manager.py                 # Master CSV + optional Google Sheets tracker
├── cold_email_agent.py               # Optional MX-verified cold outreach (off by default)
├── email_tracker.py                  # Optional Zero-OAuth Gmail IMAP watcher (off by default)
├── master_profile.json               # Verified candidate source of truth
├── resume_template.html              # Single-column ATS HTML/CSS template
├── Dockerfile & render.yaml          # 1-click free Render cloud deployment
└── applications_tracker.csv          # Permanent master job tracker sheet
```

---

## Quick Start

### 1. Automated Daily Runs on GitHub Actions (Zero Hosting)
1. Add your free Gemini API key (`GOOGLE_API_KEY`) from [Google AI Studio](https://aistudio.google.com/apikey) under **Repo Settings → Secrets and variables → Actions**.
2. Open the **Actions** tab → **Daily Job Discovery & Tailored Resume Generator** → **Run workflow**.
3. Check the **Issues** tab for your **Daily Job Digest** and **Actions → Artifacts** for your 1-page PDFs + Outreach Packs.

### 2. Deploy the Secured Web Dashboard on Render (1-Click, Free)
Click **[Deploy to Render](https://render.com/deploy?repo=https://github.com/Ragil18/J-AGENT)**, set your own `DASHBOARD_PASSWORD` (and optional `GOOGLE_API_KEY`), and click **Apply**.

### 3. Run Locally
```powershell
$env:DASHBOARD_USERNAME = "ragil"
$env:DASHBOARD_PASSWORD = "YourStrongPassword!"
python scheduler.py
# Open http://localhost:8000
```
