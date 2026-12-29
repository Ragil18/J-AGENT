# J-Agent v3 — Personal Career OS (Complete Project Walkthrough)

**J-Agent v3** (`https://github.com/Ragil18/J-AGENT`) is a **100% free ($0/month, zero credit cards)** autonomous job discovery, zero-fabrication 1-page ATS PDF resume tailoring, Next-Level Interview Study Hub, and LinkedIn Hiring Team Outreach platform.

---

## 1. End-to-End System Architecture

```mermaid
flowchart TD
    subgraph Discovery["1. Multi-Source Job Scout (job_finder.py)"]
        A1["Direct Company Career Sites (~65%)<br/>SmartRecruiters, Greenhouse, Lever, Ashby,<br/>Himalayas, Jobicy, Remotive"]
        A2["Job Boards (~35%)<br/>LinkedIn Public Guest API + JobSpy"]
        A3["Strict Guardrail Filter<br/>0-3 Yrs Only • No MIS/BPO • Chennai & India/Global Remote"]
        A1 --> A3
        A2 --> A3
    end

    subgraph Tailoring["2. LangGraph Resume Tailoring Engine (apply_agent.py)"]
        B1["Node 1: scrape_jd_node<br/>Headless Playwright Chromium"]
        B2["Node 2: tailor_resume_node<br/>Gemini 2.5 Flash Structured Output<br/>+ Deep Per-JD Dynamic Tailoring Engine"]
        B3["Zero-Fabrication Guardrails<br/>Hard Constraint Filter + Fact-Check + ATS Audit"]
        B4["Node 3: generate_pdf_node<br/>Jinja2 HTML -> Playwright 1-Page ATS PDF"]
        B1 --> B2 --> B3 --> B4
    end

    subgraph StudyOutreach["3. Study Hub & LinkedIn Outreach (outreach_pack.py)"]
        C1["MX-Verified HR Emails + LinkedIn Recruiter/HM/X-Ray Links"]
        C2["Tailored LinkedIn DM + Zero-Fabrication Cover Letter"]
        C3["Next-Level Study Guide<br/>Domain Cheat-Sheet + 3 Coding Challenges + 3 STAR Deep-Dives + System Design"]
    end

    subgraph Storage["4. Persistence & Automation"]
        D1["applications_tracker.csv / Google Sheets<br/>(sheets_manager.py)"]
        D2["GitHub Actions Daily Autopilot<br/>9:30 AM IST -> Auto-Commit + Issue Digest + ZIP Artifacts"]
    end

    subgraph WebOS["5. J-Agent v3 Career OS (scheduler.py + dashboard)"]
        E1["Hardened FastAPI Backend<br/>HMAC-SHA256 Auth • CSRF • IP Lockout • Strict CSP"]
        E2["5-View SPA Dashboard<br/>Jobs Feed • Drag Kanban • LinkedIn Hiring Team • Analytics • Profile"]
        E3["Quick-Tailor Any URL or Pasted JD Bar + Slide-Over PDF Drawer"]
        E1 --> E2 --> E3
    end

    A3 --> B1
    B4 --> C1
    B4 --> C2
    B4 --> C3
    B4 --> D1
    D1 --> E1
    D2 --> D1
```

---

## 2. Complete Tech Stack

| Layer | Technologies & Libraries | Role in the Project |
| :--- | :--- | :--- |
| **Core Language** | Python 3.12 | Backend services, AI orchestration, scraping, and automation scripts |
| **AI & Agent Orchestration** | `langgraph`, `langchain-core`, `langchain-google-genai` (Gemini 2.5 Flash), `pydantic` v2 | Stateful multi-node workflow graph (`scrape -> tailor -> render PDF -> log`), strict Pydantic JSON schema enforcement, and zero-hallucination validation |
| **Deep Offline Tailoring Engine** | Pure Python + Regex Scoring (`apply_agent.py`) | Zero-cost fallback when Gemini quota is hit—dynamically scores & re-ranks every skill, experience bullet, and project against each JD with real missing-skill detection |
| **Job Discovery & Scraping** | `playwright` (Headless Chromium), `requests`, `python-jobspy` | Scrapes Direct Company ATS APIs (SmartRecruiters, Greenhouse, Lever, Ashby), Startup Boards (Himalayas, Jobicy, Remotive), LinkedIn Guest API, and custom pasted URLs |
| **1-Page ATS PDF Engine** | `jinja2` + `playwright` PDF renderer (`resume_template.html`) | Renders pixel-perfect HTML resumes and auto-scales vertical spacing so every resume fits cleanly on **exactly 1 page** with selectable ATS text |
| **Web Backend & Auth** | `fastapi`, `uvicorn`, `hmac`/`hashlib` (SHA-256) | Serves the secured dashboard, REST APIs, inline PDF streaming, Quick-Tailor endpoint, and fail-closed login protection |
| **Frontend UI (Career OS)** | Vanilla HTML5, CSS3 (Dark & Light Mode), Vanilla ES6+ JavaScript | Zero-build SPA with Left Sidebar, Drag-and-Drop Kanban, Slide-Over PDF Drawer, `Ctrl+K` Command Palette, and `localStorage` study mastery tracking |
| **Database / Tracker** | `applications_tracker.csv` + `gspread` (optional Google Sheets) + `output/job_notes.json` | Stores every tailored application, ATS score, pipeline stage, PDF path, private notes, and follow-up dates |
| **Cloud Automation (CI/CD)** | GitHub Actions (`.github/workflows/autopilot.yml`, Node.js 24 actions) | Runs every day at **9:30 AM IST** for $0—discovers jobs, builds PDFs & Study Packs, commits tracker CSV back to `main`, posts a Daily GitHub Issue Digest, and uploads ZIP Artifacts |

---

## 3. Core Files

- [`master_profile.json`](master_profile.json) — Single Source of Truth for verified basics, experience, skills, and projects.
- [`job_finder.py`](job_finder.py) — Balanced Multi-Source Job Scout (~65% Direct Company Career Sites + Startups, ~35% LinkedIn/Indeed) with strict `0–3 yrs` and Chennai/India-Remote guardrails.
- [`apply_agent.py`](apply_agent.py) — LangGraph tailoring pipeline (`scrape_jd_node` -> `tailor_resume_node` -> `verify_zero_fabrication` -> `generate_pdf_node`) + Deep Per-JD Dynamic Tailoring Engine.
- [`resume_template.html`](resume_template.html) — Clean, ATS-parseable 1-page HTML/CSS resume template.
- [`outreach_pack.py`](outreach_pack.py) — Generates MX-verified HR contacts, LinkedIn Recruiter/Hiring Manager/X-Ray links, LinkedIn DMs, Cover Letters, and Next-Level Study Guides (Cheat-Sheet, 3 Coding Challenges, 3 STAR Deep-Dives, System Design).
- [`scheduler.py`](scheduler.py) — Hardened FastAPI server with fail-closed HMAC-SHA256 auth, CSRF tokens, IP brute-force lockout, strict CSP, and all v3 Career OS APIs.
- [`templates/dashboard.html`](templates/dashboard.html), [`static/dashboard.css`](static/dashboard.css), [`static/dashboard.js`](static/dashboard.js) — 5-view Career OS frontend (`Jobs Feed`, `Drag Kanban`, `LinkedIn Hiring Team`, `Analytics & Funnel`, `My Profile`) + Quick-Tailor Any URL/JD bar + Slide-Over PDF & Study Hub Drawer.
- [`sheets_manager.py`](sheets_manager.py) — Dual-mode Google Sheets + local CSV tracker persistence.
- [`run_v2_daily.py`](run_v2_daily.py) & [`.github/workflows/autopilot.yml`](.github/workflows/autopilot.yml) — Daily 9:30 AM IST automated cloud runner.
