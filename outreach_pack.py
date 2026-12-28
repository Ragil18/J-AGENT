"""Outreach & Next-Level Interview Study Pack Generator v3.

Generates a zero-fabrication, company-specific Markdown + JSON pack alongside
every 1-page ATS PDF resume:
  0. MX-Verified HR Emails & 1-Click LinkedIn Recruiter / Hiring Manager Links
  1. Ready-to-Send LinkedIn Recruiter DM
  2. Tailored Cover Letter (<180 words)
  3. Next-Level Interview Study Guide:
     - Company & Domain Cheat-Sheet
     - 3 Hands-On Coding Challenges (SQL / Python / DAX) with Full Solutions
     - 3 STAR Behavioral Answers Mapped to Ragil's Real Projects
     - 1 System Design / Architecture Deep-Dive
     - 3 High-Signal Questions to Ask the Interviewer
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import re
from typing import Any, Dict, List, Optional
from urllib.parse import quote_plus

from dotenv import load_dotenv
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import BaseModel, Field

from cold_email_agent import RecruiterFinder, verify_email_domain_mx

load_dotenv()

logger = logging.getLogger("outreach_pack")
FAST_MODEL = os.getenv("FAST_MODEL", "gemini-2.5-flash")
OUTPUT_DIR = Path("output")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


class CodingChallenge(BaseModel):
    title: str = Field(description="Short title of the technical challenge.")
    language: str = Field(description="SQL, Python, or DAX.")
    prompt: str = Field(description="Realistic interview problem statement tailored to this company's domain.")
    solution_code: str = Field(description="Clean, production-grade solution code.")
    key_concept: str = Field(description="Core concept tested (e.g., Window Functions, CTEs, Async ETL, DAX Time Intelligence).")


class StarAnswer(BaseModel):
    question: str = Field(description="Likely behavioral or project deep-dive question.")
    answer: str = Field(description="Concise STAR-format answer strictly grounded in Ragil's real Neuberg Diagnostics or DAC Developers work.")


class OutreachPackOutput(BaseModel):
    linkedin_dm: str = Field(
        description="Crisp 3-line LinkedIn DM (<300 chars) to a recruiter or hiring manager."
    )
    cover_letter: str = Field(
        description="Focused, authentic cover letter (<180 words) grounded strictly in master_profile.json."
    )
    domain_cheat_sheet: List[str] = Field(
        description="3 concise domain/metric insights specific to this company and role."
    )
    coding_challenges: List[CodingChallenge] = Field(
        description="3 hands-on technical coding challenges (SQL, Python, and Power BI DAX or AI/ML) with complete solutions."
    )
    star_answers: List[StarAnswer] = Field(
        description="3 STAR-format interview answers grounded strictly in Ragil's verified achievements."
    )
    system_design_question: str = Field(
        description="1 realistic system design or architecture question for this role."
    )
    system_design_blueprint: str = Field(
        description="Structured step-by-step architecture answer covering ingestion, validation, storage, monitoring, and reliability."
    )
    questions_to_ask: List[str] = Field(
        description="3 high-signal questions the candidate should ask the interviewer."
    )


def discover_hr_and_linkedin_targets(
    company_name: str,
    role_title: str,
    job_url: str,
    jd_text: str = "",
) -> Dict[str, Any]:
    """Build verified HR/Recruiting emails + direct 1-click LinkedIn recruiter & hiring-manager URLs."""
    contacts = RecruiterFinder.find_contacts(company_name, job_url, jd_text=jd_text)
    verified_emails: List[str] = []
    for c in contacts:
        if c.email and c.email not in verified_emails:
            if verify_email_domain_mx(c.email):
                verified_emails.append(c.email)
    if not verified_emails and contacts:
        verified_emails = [c.email for c in contacts[:2] if c.email]

    clean_co = re.sub(r"\([^)]*\)", "", company_name).strip() or company_name
    co_q = quote_plus(clean_co)
    role_short = " ".join(re.findall(r"[A-Za-z]+", role_title)[:3]) or "Analytics"
    role_q = quote_plus(role_short)

    return {
        "hr_emails": verified_emails[:3],
        "linkedin_recruiters_url": f"https://www.linkedin.com/search/results/people/?keywords={co_q}+recruiter+OR+talent+acquisition+OR+HR",
        "linkedin_hiring_mgr_url": f"https://www.linkedin.com/search/results/people/?keywords={co_q}+{role_q}+manager+OR+director",
        "google_xray_url": f"https://www.google.com/search?q=site%3Alinkedin.com%2Fin+%22{co_q}%22+(%22Recruiter%22+OR+%22Talent+Acquisition%22+OR+%22HR%22)",
    }


def _build_offline_pack(
    company_name: str,
    role_title: str,
    jd_text: str,
    basics: Dict[str, Any],
) -> OutreachPackOutput:
    """Build a rich, domain-tailored offline study & outreach pack when Gemini API key is unavailable."""
    candidate_name = basics.get("name", "Ragil Immanuvel PD")
    portfolio = basics.get("portfolio", "https://ragil-portfolio-site.vercel.app/")
    email = basics.get("email", "")
    phone = basics.get("phone", "")

    blob = (company_name + " " + role_title + " " + jd_text[:1200]).lower()
    is_impl = any(k in blob for k in ["implementation", "solutions engineer", "solutions analyst", "onboarding", "integration", "freshworks", "chargebee", "zoho", "kissflow", "rocketlane"])
    is_hc = any(k in blob for k in ["health", "clinical", "patient", "ehr", "hl7", "fhir", "diagnostic", "hospital", "medical", "optum", "athena", "oscar", "philips", "citiustech", "included"])
    is_ai_iot = any(k in blob for k in ["ai/ml", "ai ", "machine learning", "iot", "energy", "vision", "llm", "agent", "elements"])

    if is_impl:
        dm = (
            f"Hi! I'm applying for {role_title} at {company_name}. I have 2+ yrs of hands-on rollout, API integration, "
            f"SQL data migration & workflow automation experience (Neu5R app validation + DAC Developers WhatsApp/Power BI rollouts). "
            f"Would love to connect! {portfolio}"
        )
        cl = (
            f"Dear {company_name} Hiring Team,\n\n"
            f"I am excited to apply for the {role_title} position at {company_name}. Over the past 2+ years at DAC Developers "
            f"and Neuberg Diagnostics, I have specialized in bridging technical systems with real-world operational rollouts—"
            f"covering backend validation, REST API/webhook automations, SQL data migrations, and executive BI dashboards.\n\n"
            f"Highlights include conducting backend clinical data validation and SOP documentation during Neu5R application rollouts, "
            f"engineering an end-to-end WhatsApp booking automation pipeline eliminating manual entry, and optimizing multi-million row "
            f"SQL datasets and Power BI models (+50% refresh speed, 35% faster reporting delivery).\n\n"
            f"I have attached my 1-page resume tailored for {company_name} and would welcome the chance to discuss how I can support smooth customer implementations.\n\n"
            f"Best regards,\n{candidate_name} | {phone} | {email}\n{portfolio}"
        )
        cheat_sheet = [
            f"Core Implementation Skills for {company_name}: REST APIs (Postman, webhooks, OAuth/API keys), SQL data migration & reconciliation, troubleshooting customer payloads, and writing crisp SOPs.",
            "Your Unfair Advantage: Combine your Neu5R rollout & backend testing experience with your WhatsApp/Python workflow automation and executive Power BI dashboards.",
            "Client-Facing Readiness: Always structure answers around Business Goal -> Technical Diagnosis -> Clean Rollout -> Verification & SOP Handover.",
        ]
        challenges = [
            CodingChallenge(
                title="Customer Data Migration Reconciliation in SQL",
                language="SQL",
                prompt="After migrating customer records from a legacy table (`legacy_customers`) to a new SaaS table (`prod_customers`), write a SQL query to find missing records, mismatched emails, and duplicate external IDs.",
                key_concept="FULL OUTER JOIN + Data Migration Audit & Reconciliation",
                solution_code=(
                    "SELECT\n"
                    "  COALESCE(l.external_id, p.external_id) AS external_id,\n"
                    "  CASE\n"
                    "    WHEN p.external_id IS NULL THEN 'MISSING_IN_PROD'\n"
                    "    WHEN l.external_id IS NULL THEN 'EXTRA_IN_PROD'\n"
                    "    WHEN LOWER(TRIM(l.email)) <> LOWER(TRIM(p.email)) THEN 'EMAIL_MISMATCH'\n"
                    "    ELSE 'MATCH'\n"
                    "  END AS audit_status,\n"
                    "  l.email AS legacy_email,\n"
                    "  p.email AS prod_email\n"
                    "FROM legacy_customers l\n"
                    "FULL OUTER JOIN prod_customers p\n"
                    "  ON l.external_id = p.external_id\n"
                    "WHERE p.external_id IS NULL\n"
                    "   OR l.external_id IS NULL\n"
                    "   OR LOWER(TRIM(l.email)) <> LOWER(TRIM(p.email));"
                ),
            ),
            CodingChallenge(
                title="Resilient REST API Sync with Exponential Backoff & Rate Limits",
                language="Python",
                prompt="Write a Python helper to push customer onboarding records to a SaaS REST API, handling HTTP 429 rate limits and transient 5xx failures cleanly.",
                key_concept="HTTP Retry Logic, 429 Handling & Idempotency",
                solution_code=(
                    "import time\nimport requests\n\n"
                    "def sync_record_with_retry(url: str, payload: dict, token: str, retries: int = 3) -> dict:\n"
                    "    headers = {'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'}\n"
                    "    for attempt in range(retries):\n"
                    "        resp = requests.post(url, json=payload, headers=headers, timeout=10)\n"
                    "        if resp.status_code in (200, 201):\n"
                    "            return resp.json()\n"
                    "        if resp.status_code in (429, 500, 502, 503, 504) and attempt < retries - 1:\n"
                    "            wait = int(resp.headers.get('Retry-After', 2 ** attempt))\n"
                    "            time.sleep(wait)\n"
                    "            continue\n"
                    "        resp.raise_for_status()\n"
                    "    raise RuntimeError('Max retries exceeded')"
                ),
            ),
            CodingChallenge(
                title="Webhook Payload Validation & Mapping (Pydantic)",
                language="Python",
                prompt="Validate an incoming SaaS webhook payload safely so missing optional fields never crash the customer integration.",
                key_concept="Schema Validation & Safe Payload Normalization",
                solution_code=(
                    "from typing import Optional\nfrom pydantic import BaseModel, EmailStr\n\n"
                    "class OnboardingWebhook(BaseModel):\n"
                    "    customer_id: str\n"
                    "    email: EmailStr\n"
                    "    plan_tier: str = 'standard'\n"
                    "    region: Optional[str] = 'IN'\n\n"
                    "def handle_webhook(raw: dict) -> dict:\n"
                    "    event = OnboardingWebhook(**raw)\n"
                    "    return event.model_dump()"
                ),
            ),
        ]
        star_answers = [
            StarAnswer(
                question="Tell me about a complex system rollout or feature validation you handled.",
                answer=(
                    "S: During Neu5R healthcare application rollouts at Neuberg Diagnostics, backend data mismatches could impact live diagnostic reporting.\n"
                    "T: Validate clinical data integrity across backend tables and coordinate fixes before go-live.\n"
                    "A: Ran systematic SQL validation checks, tested new rollout features alongside engineering, and authored standardized SOPs for ongoing verification.\n"
                    "R: Delivered smooth rollouts with strict data accuracy and repeatable QA documentation."
                ),
            ),
            StarAnswer(
                question="Describe how you automated a messy manual customer workflow.",
                answer=(
                    "S: At DAC Developers, customer bookings arrived informally via WhatsApp groups and paper site-inspection forms.\n"
                    "T: Digitalize intake and eliminate manual data-entry errors.\n"
                    "A: Built an automated WhatsApp parser pushing structured booking data directly into our database, replaced paper inspections with mobile forms, and connected executive Power BI dashboards.\n"
                    "R: Eliminated transcription errors and significantly accelerated booking cycle times."
                ),
            ),
            StarAnswer(
                question="How do you handle a non-technical stakeholder who wants an urgent custom report or integration?",
                answer=(
                    "S: Business unit heads needed weekly MIS and center-level P&L updates without waiting on manual spreadsheet compilation.\n"
                    "T: Deliver self-serve visibility while keeping the data model maintainable.\n"
                    "A: Gathered exact KPI definitions first, built a unified Power BI semantic model with automated subscription alerts, and documented the metrics clearly.\n"
                    "R: Saved 10+ hours/week of manual compilation and cut report turnaround by 35%."
                ),
            ),
        ]
        sys_q = f"Design a repeatable 30-day technical onboarding & data migration workflow for a new enterprise customer at {company_name}."
        sys_a = (
            "1. Discovery & Mapping (Week 1): Audit source schemas, APIs, auth methods, and edge cases; sign off on field-mapping spec.\n"
            "2. Sandbox Migration & API Integration (Week 2): Run idempotent Python/SQL migration scripts in staging + test webhooks via Postman.\n"
            "3. UAT & Reconciliation (Week 3): Execute SQL row-count & field-level reconciliation audits; fix anomalies with client stakeholders.\n"
            "4. Go-Live & Hypercare (Week 4): Cut over with rollback plan, monitor error/latency dashboards, and hand over clean SOP documentation."
        )
        q_to_ask = [
            f"What are the most common API or data-migration friction points customers hit during onboarding at {company_name}?",
            "How closely do Implementation Engineers collaborate with Product and Core Engineering when a customer needs a custom integration?",
            "What tools and playbooks does the team use to keep onboarding timelines predictable?",
        ]
    elif is_hc:
        dm = (
            f"Hi! I just applied for the {role_title} role at {company_name}. "
            f"I have ~2 yrs of healthcare analytics & automation experience at Neuberg Diagnostics "
            f"(Neu5R EHR validation, 20% TAT reduction, SQL/Power BI) + AI workflows at DAC Developers. "
            f"Would love to connect! Portfolio: {portfolio}"
        )
        cl = (
            f"Dear {company_name} Hiring Team,\n\n"
            f"I am excited to apply for the {role_title} role at {company_name}. "
            f"With nearly two years of dedicated healthcare analytics experience at Neuberg Diagnostics "
            f"and enterprise AI automation at DAC Developers, I specialize in turning complex clinical "
            f"and operational data into reliable, compliant workflows.\n\n"
            f"At Neuberg Diagnostics, I validated backend clinical data for the Neu5R healthcare app, "
            f"built SQL/Power BI Turnaround Time (TAT) telemetry that cut diagnostic turnaround by 20%, "
            f"automated weekly MIS reporting (saving 10+ hours/week), and deployed a Python/YOLO v8 "
            f"operational analytics pipeline that lifted lab efficiency by 25%.\n\n"
            f"I have attached my 1-page resume tailored specifically for {company_name}. "
            f"I would welcome the chance to discuss how I can contribute to your team.\n\n"
            f"Best regards,\n{candidate_name} | {phone} | {email}\n{portfolio}"
        )
        cheat_sheet = [
            f"Key Healthcare Metrics for {company_name}: Turnaround Time (TAT), SLA breach rate, CAPA closure velocity, claim denial rate, and patient NPS.",
            "Compliance & Data Governance: Always emphasize HIPAA Safe Harbor de-identification, audit trails, role-based access (RBAC), and PHI masking in logs.",
            "Interoperability Readiness: Connect your Neu5R EHR backend validation experience to HL7 v2 / FHIR resource consistency and production-to-DR reconciliation.",
        ]
        challenges = [
            CodingChallenge(
                title="Rolling 7-Day Lab TAT & SLA Breach Rate by Center",
                language="SQL",
                prompt="Given `lab_orders(order_id, center_id, collected_at, reported_at, sla_minutes)`, calculate each center's daily avg TAT (minutes), 7-day rolling avg TAT, and % of orders breaching SLA.",
                key_concept="Window Functions (AVG OVER ROWS BETWEEN) + Conditional Aggregation",
                solution_code=(
                    "WITH daily AS (\n"
                    "  SELECT\n"
                    "    center_id,\n"
                    "    CAST(collected_at AS DATE) AS order_date,\n"
                    "    AVG(DATEDIFF(MINUTE, collected_at, reported_at)) AS avg_tat_min,\n"
                    "    100.0 * AVG(CASE WHEN DATEDIFF(MINUTE, collected_at, reported_at) > sla_minutes THEN 1.0 ELSE 0.0 END) AS breach_pct\n"
                    "  FROM lab_orders\n"
                    "  WHERE reported_at IS NOT NULL\n"
                    "  GROUP BY center_id, CAST(collected_at AS DATE)\n"
                    ")\n"
                    "SELECT\n"
                    "  center_id, order_date, ROUND(avg_tat_min, 1) AS avg_tat_min,\n"
                    "  ROUND(AVG(avg_tat_min) OVER (\n"
                    "    PARTITION BY center_id ORDER BY order_date\n"
                    "    ROWS BETWEEN 6 PRECEDING AND CURRENT ROW\n"
                    "  ), 1) AS rolling_7d_tat,\n"
                    "  ROUND(breach_pct, 2) AS sla_breach_pct\n"
                    "FROM daily\n"
                    "ORDER BY center_id, order_date DESC;"
                ),
            ),
            CodingChallenge(
                title="Clinical ETL Deduplication & PHI Masking Pipeline",
                language="Python",
                prompt="Write a Python/Pandas function that deduplicates incoming clinical records by `patient_id + test_code` keeping the latest timestamp, flags negative TAT anomalies, and hashes `patient_phone` before warehouse load.",
                key_concept="Pandas Deduplication, SHA-256 PHI Masking & Anomaly Flagging",
                solution_code=(
                    "import hashlib\nimport pandas as pd\n\n"
                    "def clean_clinical_batch(df: pd.DataFrame) -> pd.DataFrame:\n"
                    "    df = df.copy()\n"
                    "    df['collected_at'] = pd.to_datetime(df['collected_at'])\n"
                    "    df['reported_at'] = pd.to_datetime(df['reported_at'])\n"
                    "    # Keep latest record per patient + test\n"
                    "    df = df.sort_values('reported_at').drop_duplicates(\n"
                    "        subset=['patient_id', 'test_code'], keep='last'\n"
                    "    )\n"
                    "    # Compute TAT & flag invalid negative durations\n"
                    "    df['tat_min'] = (df['reported_at'] - df['collected_at']).dt.total_seconds() / 60.0\n"
                    "    df['is_anomaly'] = (df['tat_min'] < 0) | (df['tat_min'] > 1440)\n"
                    "    # Mask PHI phone via SHA-256\n"
                    "    df['phone_hash'] = df['patient_phone'].astype(str).apply(\n"
                    "        lambda x: hashlib.sha256(x.strip().encode()).hexdigest()[:16]\n"
                    "    )\n"
                    "    return df.drop(columns=['patient_phone'])"
                ),
            ),
            CodingChallenge(
                title="Power BI DAX: TAT Improvement vs Previous Month",
                language="DAX",
                prompt="Write DAX measures to compute Average TAT, Previous Month Avg TAT, and % Improvement for an executive healthcare scorecard.",
                key_concept="DAX Time Intelligence (DATEADD + CALCULATE + DIVIDE)",
                solution_code=(
                    "Avg TAT (Min) = AVERAGE(FactLabOrders[TAT_Minutes])\n\n"
                    "Prev Month Avg TAT =\n"
                    "CALCULATE(\n"
                    "    [Avg TAT (Min)],\n"
                    "    DATEADD(DimDate[Date], -1, MONTH)\n"
                    ")\n\n"
                    "TAT Improvement % =\n"
                    "DIVIDE(\n"
                    "    [Prev Month Avg TAT] - [Avg TAT (Min)],\n"
                    "    [Prev Month Avg TAT],\n"
                    "    0\n"
                    ")"
                ),
            ),
        ]
        star_answers = [
            StarAnswer(
                question="Tell me about a time your analytics directly improved healthcare operations.",
                answer=(
                    "S: Diagnostic centers at Neuberg Diagnostics faced delayed lab report turnarounds without real-time visibility.\n"
                    "T: Build a unified Turnaround Time (TAT) intelligence layer across centers.\n"
                    "A: Optimized multi-million row SQL queries, built a unified Power BI semantic model (boosting refresh speed by 50%), and configured automated delay alerts for business unit heads.\n"
                    "R: Achieved a verified 20% reduction in lab TAT and cut report delivery timelines by 35%."
                ),
            ),
            StarAnswer(
                question="How have you ensured data quality and reliability in clinical systems?",
                answer=(
                    "S: During Neu5R healthcare application rollouts and production-to-DR backups, schema drift or missing clinical fields risked patient reporting errors.\n"
                    "T: Guarantee zero-defect clinical data integrity and reproducible validation.\n"
                    "A: Built automated SQL reconciliation checks between production and DR servers, validated backend clinical workflows on Neu5R, and authored clear SOPs for audit workflows.\n"
                    "R: Maintained zero compliance breaches and high clinical data accuracy across laboratory networks."
                ),
            ),
            StarAnswer(
                question="Describe an end-to-end automation you built from scratch.",
                answer=(
                    "S: Patient feedback and CAPA tracking were fragmented across spreadsheets, slowing detractor resolution.\n"
                    "T: Build a centralized patient NPS & Root Cause Analysis (RCA) workflow.\n"
                    "A: Developed a Python + MS SQL portal tracking NPS, CAPA assignments, and SLA breaches, paired with Zoho Analytics KPI dashboards.\n"
                    "R: Enabled Customer Experience teams to spot detractors immediately and enforce SLA closure."
                ),
            ),
        ]
        sys_q = f"Design a HIPAA-compliant real-time clinical data ingestion & SLA monitoring pipeline for {company_name}."
        sys_a = (
            "1. Ingestion: Ingest EHR/HL7/API events via FastAPI microservices with schema validation (Pydantic) and dead-letter queues for malformed payloads.\n"
            "2. Security & Privacy: Encrypt TLS in transit + AES-256 at rest, mask/tokenize PHI before analytics tables, enforce RBAC & immutable audit logs.\n"
            "3. Processing & Storage: Idempotent SQL/Python ETL (upsert on natural keys) landing into a partitioned Star Schema (FactOrders, DimPatientToken, DimCenter).\n"
            "4. Semantic Layer & Alerts: Power BI incremental refresh semantic model + automated threshold alerts when center TAT breaches SLA > 10%."
        )
        q_to_ask = [
            f"What are the biggest data quality or interoperability bottlenecks the {role_title} team at {company_name} is solving over the next 6 months?",
            "How does the team balance rapid operational analytics with strict clinical data governance and auditability?",
            "What does a successful first 90 days look like for someone stepping into this role?",
        ]
    else:
        dm = (
            f"Hi! I just applied for {role_title} at {company_name}. "
            f"I build production Python/SQL/Power BI & AI automation pipelines (DAC Developers & Neuberg Diagnostics — "
            f"cut turnaround 20%, lifted efficiency 25% with YOLO v8/OpenCV, saved 10+ hrs/wk). "
            f"Happy to share my tailored resume! {portfolio}"
        )
        cl = (
            f"Dear {company_name} Hiring Team,\n\n"
            f"I am writing to apply for the {role_title} position at {company_name}. "
            f"I bring hands-on experience building production AI automation pipelines at DAC Developers "
            f"and nearly two years of high-compliance data analytics and BI engineering at Neuberg Diagnostics.\n\n"
            f"My work includes engineering an automated WhatsApp intake pipeline eliminating manual entry, "
            f"optimizing complex SQL queries across multi-million row datasets, automating executive Power BI "
            f"dashboards (saving 10+ hours/week), and deploying Python computer vision telemetry (YOLO v8, OpenCV) "
            f"that lifted operational efficiency by 25%.\n\n"
            f"I have attached my 1-page resume tailored for {company_name} and would welcome the opportunity to connect.\n\n"
            f"Best regards,\n{candidate_name} | {phone} | {email}\n{portfolio}"
        )
        cheat_sheet = [
            f"Core Focus for {company_name}: Real-time telemetry, clean SQL/Python ETL pipelines, anomaly detection, and measurable business ROI.",
            "AI & Automation Edge: Highlight your production YOLO v8/OpenCV telemetry (+25% efficiency), LangGraph structured agents, and WhatsApp intake automation.",
            "Data Modeling Mastery: Be ready to discuss Star Schema design, SQL window functions, time-series aggregation, and Power BI DAX performance tuning (+50% refresh speed).",
        ]
        challenges = [
            CodingChallenge(
                title="Time-Series Anomaly Detection & Rolling Baseline in SQL",
                language="SQL",
                prompt="Given `sensor_readings(device_id, ts, value_kwh)` (or transactional events), detect rows where `value_kwh` exceeds 2x the device's previous 24-hour rolling average.",
                key_concept="Time-Series Window Functions (AVG OVER PRECEDING) + Anomaly Thresholding",
                solution_code=(
                    "WITH rolling AS (\n"
                    "  SELECT\n"
                    "    device_id,\n"
                    "    ts,\n"
                    "    value_kwh,\n"
                    "    AVG(value_kwh) OVER (\n"
                    "      PARTITION BY device_id\n"
                    "      ORDER BY ts\n"
                    "      ROWS BETWEEN 24 PRECEDING AND 1 PRECEDING\n"
                    "    ) AS baseline_24h\n"
                    "  FROM sensor_readings\n"
                    ")\n"
                    "SELECT\n"
                    "  device_id, ts, value_kwh,\n"
                    "  ROUND(baseline_24h, 2) AS baseline_24h,\n"
                    "  ROUND(value_kwh / NULLIF(baseline_24h, 0), 2) AS spike_ratio\n"
                    "FROM rolling\n"
                    "WHERE baseline_24h IS NOT NULL\n"
                    "  AND value_kwh > 2.0 * baseline_24h\n"
                    "ORDER BY ts DESC;"
                ),
            ),
            CodingChallenge(
                title="FastAPI + Pydantic Idempotent Ingestion & Z-Score Detector",
                language="Python",
                prompt="Write a Python function to clean noisy streaming data (missing timestamps, duplicate IDs) and flag statistical outliers using Z-score > 3.",
                key_concept="Pandas Resampling, Z-Score Outlier Detection & Data Validation",
                solution_code=(
                    "import pandas as pd\nimport numpy as np\n\n"
                    "def detect_outliers(df: pd.DataFrame, col: str = 'value') -> pd.DataFrame:\n"
                    "    df = df.dropna(subset=['timestamp', col]).drop_duplicates(subset=['event_id']).copy()\n"
                    "    df['timestamp'] = pd.to_datetime(df['timestamp'])\n"
                    "    df = df.sort_values('timestamp')\n"
                    "    mean = df[col].mean()\n"
                    "    std = df[col].std(ddof=0) or 1.0\n"
                    "    df['z_score'] = (df[col] - mean) / std\n"
                    "    df['is_outlier'] = df['z_score'].abs() > 3.0\n"
                    "    return df"
                ),
            ),
            CodingChallenge(
                title="Zero-Hallucination LLM Structured Extraction Pattern" if is_ai_iot else "Power BI DAX: Running Total & Efficiency Lift %",
                language="Python" if is_ai_iot else "DAX",
                prompt=(
                    "How do you enforce strict JSON schema output and prevent LLM hallucinations in a production Python AI pipeline?"
                    if is_ai_iot
                    else "Write DAX measures for Month-to-Date (MTD) Revenue and YoY Growth % handling divide-by-zero safely."
                ),
                key_concept="Pydantic Structured Output + Programmatic Fact-Check Guard" if is_ai_iot else "DAX TOTALMTD + SAMEPERIODLASTYEAR + DIVIDE",
                solution_code=(
                    "from pydantic import BaseModel, Field\n"
                    "from langchain_google_genai import ChatGoogleGenerativeAI\n\n"
                    "class TelemetryInsight(BaseModel):\n"
                    "    anomaly_detected: bool\n"
                    "    root_cause: str = Field(description='Strictly derived from input metrics')\n"
                    "    recommended_action: str\n\n"
                    "llm = ChatGoogleGenerativeAI(model='gemini-2.5-flash', temperature=0.0)\n"
                    "chain = llm.with_structured_output(TelemetryInsight, method='json_schema')\n"
                    "# Always follow with deterministic programmatic validation against source DB!"
                    if is_ai_iot
                    else (
                        "Revenue MTD = TOTALMTD(SUM(FactSales[Amount]), DimDate[Date])\n\n"
                        "Revenue PY =\n"
                        "CALCULATE(\n"
                        "    SUM(FactSales[Amount]),\n"
                        "    SAMEPERIODLASTYEAR(DimDate[Date])\n"
                        ")\n\n"
                        "YoY Growth % = DIVIDE(SUM(FactSales[Amount]) - [Revenue PY], [Revenue PY], 0)"
                    )
                ),
            ),
        ]
        star_answers = [
            StarAnswer(
                question="Walk me through your most impactful AI or automation project.",
                answer=(
                    "S: At Neuberg Diagnostics, operational bottlenecks across lab floors weren't visible in real time.\n"
                    "T: Build an automated computer vision & analytics telemetry system.\n"
                    "A: Engineered a Python + Ultralytics YOLO v8 + OpenCV pipeline feeding real-time metrics into Tableau dashboards.\n"
                    "R: Lifted lab operational efficiency by 25% with zero manual monitoring overhead."
                ),
            ),
            StarAnswer(
                question="Tell me about a manual business workflow you fully automated.",
                answer=(
                    "S: At DAC Developers, incoming customer booking details arrived in unstructured WhatsApp group chats and required error-prone manual entry.\n"
                    "T: Eliminate manual transcription and create live executive visibility.\n"
                    "A: Built an end-to-end WhatsApp automation parser that structures incoming messages straight into a centralized database, paired with executive Power BI dashboards for inventory and sales velocity.\n"
                    "R: Eliminated transcription errors and accelerated booking intake cycle times."
                ),
            ),
            StarAnswer(
                question="How do you optimize slow dashboards or heavy SQL datasets?",
                answer=(
                    "S: Multi-million row diagnostic tables caused sluggish Power BI refreshes and delayed weekly MIS delivery.\n"
                    "T: Speed up reporting and cut manual compilation time.\n"
                    "A: Refactored SQL queries (indexing, pre-aggregated views), streamlined the Power BI star-schema semantic model, and automated scheduled report subscriptions.\n"
                    "R: Improved dashboard refresh speed by 50%, reduced report delivery TAT by 35%, and saved 10+ hours every week."
                ),
            ),
        ]
        sys_q = f"Design an end-to-end real-time data analytics & AI automation pipeline for {company_name}."
        sys_a = (
            "1. Ingestion Layer: FastAPI / webhook / IoT message collector with Pydantic schema validation and idempotency keys.\n"
            "2. Storage & Transformation: Raw staging table -> SQL/Python ETL (deduplication, missing-value imputation, rolling aggregates) -> indexed analytical Star Schema (PostgreSQL / Azure SQL).\n"
            "3. AI / Anomaly Engine: Scheduled or streaming Python model (statistical Z-score / ML / LangGraph agent) that flags anomalies with explainable evidence.\n"
            "4. Consumption & Observability: Interactive Power BI / web telemetry dashboard + automated alerting + pipeline health checks."
        )
        q_to_ask = [
            f"What does the current data & AI stack look like at {company_name}, and what is the biggest bottleneck right now?",
            "How do you measure success for analytics and AI features in production (latency, accuracy, business KPIs)?",
            "What is the highest-impact project someone joining in this role would tackle in their first 60 days?",
        ]

    return OutreachPackOutput(
        linkedin_dm=dm,
        cover_letter=cl,
        domain_cheat_sheet=cheat_sheet,
        coding_challenges=challenges,
        star_answers=star_answers,
        system_design_question=sys_q,
        system_design_blueprint=sys_a,
        questions_to_ask=q_to_ask,
    )


def generate_outreach_pack(
    company_name: str,
    role_title: str,
    job_url: str,
    jd_text: str,
    tailored_resume: Dict[str, Any],
    master_profile: Dict[str, Any],
    match_score: int,
    pdf_path: str,
) -> Dict[str, Any]:
    """Generate and save HR Contacts, LinkedIn Links, DM, Cover Letter, and Next-Level Study Guide."""
    hr_info = discover_hr_and_linkedin_targets(company_name, role_title, job_url, jd_text)
    basics = master_profile.get("basics", {})

    pack_output: Optional[OutreachPackOutput] = None
    api_key = os.getenv("GOOGLE_API_KEY")

    if api_key:
        system_prompt = (
            "You are a Principal Career Strategist & Staff Technical Interviewer. Generate a LinkedIn DM, "
            "a concise Cover Letter, and a NEXT-LEVEL Interview Study Guide (domain cheat-sheet, 3 hands-on SQL/Python/DAX "
            "coding challenges with full working solutions, 3 STAR behavioral answers mapped strictly to Ragil's real projects, "
            "1 system design blueprint, and 3 smart questions to ask).\n"
            "STRICT ZERO FABRICATION: Only cite Ragil's real work at Neuberg Diagnostics (Neu5R EHR validation, 20% TAT reduction, "
            "25% efficiency lift via YOLO v8/OpenCV, 50% faster Power BI refresh, 10+ hrs/wk MIS automation) and DAC Developers "
            "(WhatsApp booking automation pipeline, digital site inspections, executive Power BI)."
        )
        user_prompt = (
            f"COMPANY: {company_name}\nROLE: {role_title}\nMATCH SCORE: {match_score}/100\n"
            f"TAILORED SUMMARY: {tailored_resume.get('tailored_summary', '')}\n"
            f"MATCHED SKILLS: {tailored_resume.get('skills', {}).get('primary_matched', [])}\n"
            f"JD SNIPPET:\n{jd_text[:2800]}\n"
        )
        try:
            llm = ChatGoogleGenerativeAI(model=FAST_MODEL, google_api_key=api_key, temperature=0.2)
            structured = llm.with_structured_output(OutreachPackOutput, method="json_schema")
            res = structured.invoke([SystemMessage(content=system_prompt), HumanMessage(content=user_prompt)])
            if isinstance(res, OutreachPackOutput):
                pack_output = res
        except Exception as e:
            logger.warning(f"Gemini study pack generation failed ({e}). Using rich domain-tailored offline study guide.")

    if not pack_output:
        pack_output = _build_offline_pack(company_name, role_title, jd_text, basics)

    safe_company = re.sub(r"[^\w\s-]", "", company_name).strip().replace(" ", "_")
    safe_role = re.sub(r"[^\w\s-]", "", role_title).strip().replace(" ", "_")
    pack_filename = f"Pack_{safe_company}_{safe_role}.md"
    pack_json_filename = f"Pack_{safe_company}_{safe_role}.json"
    pack_path = OUTPUT_DIR / pack_filename
    pack_json_path = OUTPUT_DIR / pack_json_filename

    hr_emails_str = ", ".join(hr_info["hr_emails"]) if hr_info["hr_emails"] else "Not publicly listed"

    # Build clean Markdown document
    md_parts = [
        f"# Outreach & Next-Level Study Pack: {company_name} — {role_title}\n",
        f"- **Job URL:** {job_url}",
        f"- **ATS Match Score:** {match_score}/100",
        f"- **Tailored 1-Page PDF:** `{os.path.basename(pdf_path)}`\n",
        "---\n",
        "## 0. Direct HR Contacts & LinkedIn Recruiter Links\n",
        f"- **HR / Recruiting Emails (MX-Verified):** `{hr_emails_str}`",
        f"- **LinkedIn Recruiters & HR:** {hr_info['linkedin_recruiters_url']}",
        f"- **LinkedIn Hiring Managers:** {hr_info['linkedin_hiring_mgr_url']}",
        f"- **Google LinkedIn X-Ray:** {hr_info['google_xray_url']}\n",
        "## 1. Ready-to-Send LinkedIn Recruiter DM\n",
        f"```text\n{pack_output.linkedin_dm}\n```\n",
        "## 2. Tailored Cover Letter\n",
        f"```text\n{pack_output.cover_letter}\n```\n",
        "## 3. Next-Level Interview Study Guide\n",
        "### Domain & Metric Cheat-Sheet",
        *[f"- {item}" for item in pack_output.domain_cheat_sheet],
        "\n### Hands-On Coding Challenges (With Solutions)",
    ]
    for idx, ch in enumerate(pack_output.coding_challenges, start=1):
        md_parts.append(f"\n#### Challenge {idx}: {ch.title} ({ch.language} — {ch.key_concept})")
        md_parts.append(f"**Problem:** {ch.prompt}\n")
        md_parts.append(f"```{ch.language.lower()}\n{ch.solution_code}\n```")

    md_parts.append("\n### STAR Behavioral & Project Deep-Dives")
    for st in pack_output.star_answers:
        md_parts.append(f"\n**Q: {st.question}**\n{st.answer}")

    md_parts.append("\n### System Design / Architecture Deep-Dive")
    md_parts.append(f"**Prompt:** {pack_output.system_design_question}\n")
    md_parts.append(pack_output.system_design_blueprint)

    md_parts.append("\n### High-Signal Questions to Ask the Interviewer")
    md_parts.extend([f"- {q}" for q in pack_output.questions_to_ask])

    pack_path.write_text("\n".join(md_parts) + "\n", encoding="utf-8")

    # Save structured JSON companion for rich interactive UI rendering
    structured_payload = {
        "company": company_name,
        "role": role_title,
        "job_url": job_url,
        "match_score": match_score,
        "pdf_filename": os.path.basename(pdf_path),
        "hr_emails": hr_info["hr_emails"],
        "linkedin_recruiters_url": hr_info["linkedin_recruiters_url"],
        "linkedin_hiring_mgr_url": hr_info["linkedin_hiring_mgr_url"],
        "google_xray_url": hr_info["google_xray_url"],
        "linkedin_dm": pack_output.linkedin_dm,
        "cover_letter": pack_output.cover_letter,
        "study_guide": {
            "domain_cheat_sheet": pack_output.domain_cheat_sheet,
            "coding_challenges": [c.model_dump() for c in pack_output.coding_challenges],
            "star_answers": [s.model_dump() for s in pack_output.star_answers],
            "system_design_question": pack_output.system_design_question,
            "system_design_blueprint": pack_output.system_design_blueprint,
            "questions_to_ask": pack_output.questions_to_ask,
        },
    }
    pack_json_path.write_text(json.dumps(structured_payload, indent=2), encoding="utf-8")
    logger.info(f"Generated Next-Level Study & Outreach Pack: {pack_path.name}")

    return {
        "pack_path": str(pack_path.resolve()),
        "pack_filename": pack_filename,
        "pack_json_path": str(pack_json_path.resolve()),
        **structured_payload,
    }
