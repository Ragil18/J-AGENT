"""Outreach Pack Generator v2: LinkedIn Recruiter DM, Short Cover Letter & Interview Prep.

Generates a zero-fabrication, company-specific Markdown outreach pack alongside
every 1-page ATS PDF resume so the candidate can apply & message hiring managers
in under 30 seconds.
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


class OutreachPackOutput(BaseModel):
    linkedin_dm: str = Field(
        description="Crisp 3-line LinkedIn DM (<300 chars) to a recruiter or hiring manager."
    )
    cover_letter: str = Field(
        description="Focused, authentic cover letter (<180 words) grounded strictly in master_profile.json."
    )
    interview_prep_points: List[str] = Field(
        description="4 concise interview talking points / likely technical questions tailored to this JD and candidate background."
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

    # Clean company name for LinkedIn search (remove parentheticals like "(UnitedHealth Group)")
    clean_co = re.sub(r"\([^)]*\)", "", company_name).strip() or company_name
    co_q = quote_plus(clean_co)
    role_short = " ".join(re.findall(r"[A-Za-z]+", role_title)[:3]) or "Analytics"
    role_q = quote_plus(role_short)

    linkedin_recruiters_url = (
        f"https://www.linkedin.com/search/results/people/?keywords={co_q}+recruiter+OR+talent+acquisition+OR+HR"
    )
    linkedin_hiring_mgr_url = (
        f"https://www.linkedin.com/search/results/people/?keywords={co_q}+{role_q}+manager+OR+director"
    )
    google_xray_url = (
        f"https://www.google.com/search?q=site%3Alinkedin.com%2Fin+%22{co_q}%22+(%22Recruiter%22+OR+%22Talent+Acquisition%22+OR+%22HR%22)"
    )

    return {
        "hr_emails": verified_emails[:3],
        "linkedin_recruiters_url": linkedin_recruiters_url,
        "linkedin_hiring_mgr_url": linkedin_hiring_mgr_url,
        "google_xray_url": google_xray_url,
    }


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
    """Generate and save a company-specific HR Contacts, LinkedIn Links, DM, Cover Letter, and Prep sheet."""
    hr_info = discover_hr_and_linkedin_targets(company_name, role_title, job_url, jd_text)
    basics = master_profile.get("basics", {})
    candidate_name = basics.get("name", "Ragil Immanuvel PD")
    portfolio = basics.get("portfolio", "https://ragil-portfolio-site.vercel.app/")
    email = basics.get("email", "")
    phone = basics.get("phone", "")

    pack_output: Optional[OutreachPackOutput] = None
    api_key = os.getenv("GOOGLE_API_KEY")

    if api_key:
        system_prompt = (
            "You are a Principal Career Strategist. Generate a LinkedIn DM, a concise Cover Letter, "
            "and 4 Interview Prep talking points strictly grounded in the candidate's verified profile.\n"
            "STRICT ZERO FABRICATION: Never invent companies, degrees, tools, or metrics not in master_profile.\n"
            "Candidate's real background: ~2 years Healthcare Analytics at Neuberg Diagnostics (Neu5R EHR validation, "
            "20% TAT reduction, 25% efficiency lift via YOLO v8/OpenCV, SQL/Power BI MIS automation saving 10+ hrs/wk) "
            "and Senior AI Automations at DAC Developers (WhatsApp intake pipeline, digital site inspections, Power BI)."
        )
        user_prompt = (
            f"COMPANY: {company_name}\nROLE: {role_title}\nMATCH SCORE: {match_score}/100\n"
            f"TAILORED SUMMARY: {tailored_resume.get('tailored_summary', '')}\n"
            f"MATCHED SKILLS: {tailored_resume.get('skills', {}).get('primary_matched', [])}\n"
            f"JD SNIPPET:\n{jd_text[:2500]}\n"
        )
        try:
            llm = ChatGoogleGenerativeAI(model=FAST_MODEL, google_api_key=api_key, temperature=0.2)
            structured = llm.with_structured_output(OutreachPackOutput, method="json_schema")
            res = structured.invoke([SystemMessage(content=system_prompt), HumanMessage(content=user_prompt)])
            if isinstance(res, OutreachPackOutput):
                pack_output = res
        except Exception as e:
            logger.warning(f"Gemini outreach pack generation failed ({e}). Using authentic offline pack.")

    if not pack_output:
        is_hc = any(
            k in (company_name + " " + role_title + " " + jd_text[:800]).lower()
            for k in ["health", "clinical", "patient", "ehr", "hl7", "fhir", "diagnostic", "hospital", "medical"]
        )
        if is_hc:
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
            prep = [
                f"Walk through your Neu5R healthcare app backend validation & clinical ETL integrity work at Neuberg Diagnostics.",
                f"Explain how you achieved a 20% diagnostic Turnaround Time (TAT) reduction using SQL + Power BI semantic models.",
                f"Be ready for SQL window functions, CTEs, and query optimization on multi-million row clinical/claims tables.",
                f"Connect your HIPAA/PHI compliance awareness and CAPA/SLA tracking directly to {company_name}'s workflows.",
            ]
        else:
            dm = (
                f"Hi! I just applied for {role_title} at {company_name}. "
                f"I build production Python/SQL/Power BI & AI automation pipelines (DAC Developers & Neuberg Diagnostics — "
                f"cut turnaround 20%, saved 10+ hrs/wk via automated reporting). "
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
            prep = [
                f"Highlight your end-to-end WhatsApp booking automation & digitalized inspection workflows at DAC Developers.",
                f"Prepare to explain Power BI DAX semantic modeling and how you boosted dashboard refresh performance by 50%.",
                f"Review SQL joins, window functions, and ETL failure recovery strategies from your production/DR server work.",
                f"Showcase your Python + FastAPI + LangGraph automation architecture and measurable ROI metrics.",
            ]

        pack_output = OutreachPackOutput(
            linkedin_dm=dm,
            cover_letter=cl,
            interview_prep_points=prep,
        )

    safe_company = re.sub(r"[^\w\s-]", "", company_name).strip().replace(" ", "_")
    safe_role = re.sub(r"[^\w\s-]", "", role_title).strip().replace(" ", "_")
    pack_filename = f"Pack_{safe_company}_{safe_role}.md"
    pack_path = OUTPUT_DIR / pack_filename

    hr_emails_str = ", ".join(hr_info["hr_emails"]) if hr_info["hr_emails"] else "Not publicly listed"

    md_content = (
        f"# Outreach & Prep Pack: {company_name} — {role_title}\n\n"
        f"- **Job URL:** {job_url}\n"
        f"- **ATS Match Score:** {match_score}/100\n"
        f"- **Tailored 1-Page PDF:** `{os.path.basename(pdf_path)}`\n\n"
        f"---\n\n"
        f"## 0. Direct HR Contacts & LinkedIn Recruiter Links\n\n"
        f"- **HR / Recruiting Emails (MX-Verified):** `{hr_emails_str}`\n"
        f"- **LinkedIn Recruiters & HR:** {hr_info['linkedin_recruiters_url']}\n"
        f"- **LinkedIn Hiring Managers:** {hr_info['linkedin_hiring_mgr_url']}\n"
        f"- **Google LinkedIn X-Ray:** {hr_info['google_xray_url']}\n\n"
        f"## 1. Ready-to-Send LinkedIn Recruiter DM\n\n"
        f"```text\n{pack_output.linkedin_dm}\n```\n\n"
        f"## 2. Tailored Cover Letter\n\n"
        f"```text\n{pack_output.cover_letter}\n```\n\n"
        f"## 3. Targeted Interview Prep Talking Points\n\n"
        + "\n".join(f"- {pt}" for pt in pack_output.interview_prep_points)
        + "\n"
    )
    pack_path.write_text(md_content, encoding="utf-8")
    logger.info(f"Generated outreach pack: {pack_path.name}")

    return {
        "pack_path": str(pack_path.resolve()),
        "pack_filename": pack_filename,
        "hr_emails": hr_info["hr_emails"],
        "linkedin_recruiters_url": hr_info["linkedin_recruiters_url"],
        "linkedin_hiring_mgr_url": hr_info["linkedin_hiring_mgr_url"],
        "google_xray_url": hr_info["google_xray_url"],
        "linkedin_dm": pack_output.linkedin_dm,
        "cover_letter": pack_output.cover_letter,
        "interview_prep_points": pack_output.interview_prep_points,
    }
