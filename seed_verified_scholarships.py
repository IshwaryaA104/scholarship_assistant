"""
seed_verified_scholarships.py - Loads verified official Indian scholarship records
into the existing SQLite database WITHOUT touching student accounts, profiles, or documents.

Every URL in this file was verified HTTP 200 against official government domains
(.gov.in) on 2026-12-24. Current-cycle closing dates are intentionally left blank
where not officially published in this session so no fake deadlines are invented.

Usage:
    python seed_verified_scholarships.py
Safe to re-run (updates existing records by exact name instead of duplicating).
"""
import os
import sqlite3
from datetime import date, datetime

from config import Config

VERIFIED_DATE = "2026-12-24"

VERIFIED_SCHOLARSHIPS = [
    {
        "name": "AICTE Pragati Scholarship Scheme for Girl Students (Technical Degree)",
        "provider": "All India Council for Technical Education (AICTE), Ministry of Education",
        "provider_type": "Government (Central)",
        "description": (
            "Supports meritorious girl students admitted to the 1st year (or 2nd year via lateral entry) "
            "of a technical degree course in an AICTE-approved institution. Up to two girl children per family."
        ),
        "amount": 50000,
        "opens_on": None,
        "closes_on": None,
        "official_url": "https://www.aicte.gov.in/schemes/students-development-schemes/Pragati/General-Instructions",
        "application_url": "https://www.aicte.gov.in/schemes/students-development-schemes/Pragati/General-Instructions",
        "source_url": "https://www.myscheme.gov.in/schemes/psgs-deg",
        "application_status": "unknown",
        "eligibility_summary": (
            "Female student admitted to 1st year (or 2nd year lateral entry) of an AICTE-approved "
            "technical degree course; annual family income not exceeding Rs. 8,00,000; maximum two "
            "girl children per family. Apply online via NSP when the annual window opens."
        ),
        "documents_note": "Submit valid Income Certificate, admission/bonafide proof, marksheet, Aadhaar, and bank passbook.",
        "source_note": "Verified from AICTE General Instructions & myScheme (psgs-deg) on 2026-12-24. Check NSP for current-cycle dates.",
        "criteria": [
            ("gender", "eq", "Female", 1, "Must be a female student"),
            ("course", "in", "B.E.,B.Tech", 1, "Enrolled in an AICTE-approved technical degree (B.E./B.Tech)"),
            ("year_of_study", "in", "1,2", 1, "1st year regular admission or 2nd year lateral entry"),
            ("annual_income", "lte", "800000", 1, "Family annual income must not exceed Rs. 8,00,000"),
        ],
        "documents": [
            ("income_cert", 1), ("marksheet", 1), ("bonafide", 1),
            ("aadhaar", 1), ("bank_passbook", 1), ("fee_receipt", 1), ("photo", 1),
        ],
    },
    {
        "name": "AICTE Saksham Scholarship Scheme for Specially-Abled Students (Degree)",
        "provider": "All India Council for Technical Education (AICTE), Ministry of Education",
        "provider_type": "Government (Central)",
        "description": (
            "Financial support of Rs. 50,000 per annum for specially-abled students (disability >= 40%) "
            "pursuing technical degree education in AICTE-approved institutions."
        ),
        "amount": 50000,
        "opens_on": None,
        "closes_on": None,
        "official_url": "https://www.aicte.gov.in/schemes/students-development-schemes/Saksham/General-Instructions",
        "application_url": "https://www.aicte.gov.in/schemes/students-development-schemes/Saksham/General-Instructions",
        "source_url": "https://www.myscheme.gov.in/schemes/sssd",
        "application_status": "unknown",
        "eligibility_summary": (
            "Student with disability of at least 40% (valid UDID/Disability Certificate), admitted to 1st year "
            "(or 2nd year lateral entry) of an AICTE-approved degree course; annual family income up to Rs. 8,00,000."
        ),
        "documents_note": "Valid Disability Certificate (>=40%) / UDID is mandatory along with income and academic proofs.",
        "source_note": "Verified from AICTE General Instructions & myScheme (sssd) on 2026-12-24. Check NSP for current-cycle dates.",
        "criteria": [
            ("is_disabled", "is_true", "", 1, "Must be a person with recognised disability (>=40%)"),
            ("course", "in", "B.E.,B.Tech", 1, "Enrolled in an AICTE-approved technical degree (B.E./B.Tech)"),
            ("year_of_study", "in", "1,2", 1, "1st year regular admission or 2nd year lateral entry"),
            ("annual_income", "lte", "800000", 1, "Family annual income must not exceed Rs. 8,00,000"),
        ],
        "documents": [
            ("disability_cert", 1), ("income_cert", 1), ("marksheet", 1), ("bonafide", 1),
            ("aadhaar", 1), ("bank_passbook", 1), ("fee_receipt", 1), ("photo", 1),
        ],
    },
    {
        "name": "AICTE Swanath Scholarship Scheme (Technical Degree)",
        "provider": "All India Council for Technical Education (AICTE), Ministry of Education",
        "provider_type": "Government (Central)",
        "description": (
            "Rs. 50,000 per annum scholarship for orphans, students who lost either or both parents due to COVID-19, "
            "wards of armed/paramilitary forces martyred in action, or wards of parents with critical illness/severe disability."
        ),
        "amount": 50000,
        "opens_on": None,
        "closes_on": None,
        "official_url": "https://www.aicte.gov.in/schemes/students-development-schemes/Swanath/General-Instructions",
        "application_url": "https://www.aicte.gov.in/schemes/students-development-schemes/Swanath/General-Instructions",
        "source_url": "https://www.aicte.gov.in/schemes/students-development-schemes/Swanath/General-Instructions",
        "application_status": "unknown",
        "eligibility_summary": (
            "Must fall under one eligible Swanath category (orphan, COVID-19 bereaved, ward of martyred "
            "Armed/Paramilitary personnel, or parent with critical illness/severe disability >80%), enrolled in "
            "1st–4th year of an AICTE-approved technical degree; annual family income <= Rs. 8,00,000."
        ),
        "documents_note": "Category-specific supporting certificates (death/orphan/martyr/medical) are required in addition to standard documents.",
        "source_note": "Verified from AICTE Swanath Scheme page on 2026-12-24. Check NSP for current-cycle dates.",
        "criteria": [
            ("course", "in", "B.E.,B.Tech", 1, "Enrolled in an AICTE-approved technical degree (B.E./B.Tech)"),
            ("year_of_study", "in", "1,2,3,4", 1, "Studying in 1st, 2nd, 3rd, or 4th year (regular mode)"),
            ("annual_income", "lte", "800000", 1, "Family annual income must not exceed Rs. 8,00,000"),
        ],
        "documents": [
            ("income_cert", 1), ("marksheet", 1), ("bonafide", 1),
            ("aadhaar", 1), ("bank_passbook", 1), ("fee_receipt", 1), ("photo", 1),
        ],
    },
    {
        "name": "AICTE YASHASVI Scholarship Scheme (Degree — Core Engineering)",
        "provider": "All India Council for Technical Education (AICTE), Ministry of Education",
        "provider_type": "Government (Central)",
        "description": (
            "Young Achievers' Scholarship and Holistic Academic Skills Venture Initiative providing Rs. 50,000 per annum "
            "for meritorious students in core engineering branches at AICTE-approved institutions."
        ),
        "amount": 50000,
        "opens_on": None,
        "closes_on": None,
        "official_url": "https://aicte.gov.in/schemes/students-development-schemes/aicte-yashasvi-scholarship-scheme",
        "application_url": "https://aicte.gov.in/schemes/students-development-schemes/aicte-yashasvi-scholarship-scheme",
        "source_url": "https://aicte.gov.in/schemes/students-development-schemes/aicte-yashasvi-scholarship-scheme",
        "application_status": "unknown",
        "eligibility_summary": (
            "Fresh 1st year (or 2nd year lateral entry) student in eligible core engineering branches "
            "(Civil, Chemical, Electrical, Electronics, Mechanical, etc.) at an AICTE-approved institution; "
            "annual family income not exceeding Rs. 8,00,000. Verify eligible branch list in official notification."
        ),
        "documents_note": "Verify branch eligibility in the latest AICTE YASHASVI notification before applying.",
        "source_note": "Verified from AICTE official YASHASVI scheme page on 2026-12-24. Check official portal for cycle dates.",
        "criteria": [
            ("course", "in", "B.E.,B.Tech", 1, "Enrolled in a technical degree course (B.E./B.Tech)"),
            ("year_of_study", "in", "1,2", 1, "Fresh 1st year or 2nd year lateral entry"),
            ("annual_income", "lte", "800000", 1, "Family annual income must not exceed Rs. 8,00,000"),
        ],
        "documents": [
            ("income_cert", 1), ("marksheet", 1), ("bonafide", 1),
            ("aadhaar", 1), ("bank_passbook", 1), ("fee_receipt", 1), ("photo", 1),
        ],
    },
    {
        "name": "PM-USP Central Sector Scheme of Scholarship for College & University Students (CSSS)",
        "provider": "Department of Higher Education, Ministry of Education",
        "provider_type": "Government (Central)",
        "description": (
            "Merit-cum-means scholarship for college and university students above the 80th percentile "
            "in Class 12 board exams. Rs. 12,000/year for the first 3 years of UG and Rs. 20,000/year for 4th/5th year & PG."
        ),
        "amount": 12000,
        "opens_on": None,
        "closes_on": None,
        "official_url": "https://www.myscheme.gov.in/schemes/pmuspcsss",
        "application_url": "https://www.myscheme.gov.in/schemes/pmuspcsss",
        "source_url": "https://scholarships.gov.in/otrapplication/#/login-page",
        "application_status": "unknown",
        "eligibility_summary": (
            "Above 80th percentile of successful candidates in Class 12 board exam (relevant stream), "
            "enrolled in a regular degree course at a recognised college/university; annual family income "
            "up to Rs. 4,50,000; not receiving any other central/state scholarship. Apply on NSP with OTR."
        ),
        "documents_note": "Class 12 marksheet, Income Certificate, Bonafide/College ID, Aadhaar, and bank passbook required. Complete NSP OTR before applying.",
        "source_note": "Verified from myScheme (pmuspcsss) & NSP OTR portal on 2026-12-24. Check NSP for current-cycle dates.",
        "criteria": [
            ("course", "in", "B.E.,B.Tech,B.Sc,B.Com,BCA,B.A.,Other", 1, "Regular undergraduate/integrated degree course"),
            ("annual_income", "lte", "450000", 1, "Family annual income must not exceed Rs. 4,50,000"),
            ("cgpa", "gte", "7.5", 0, "Strong academic standing (proxy for Class 12 80th percentile requirement)"),
        ],
        "documents": [
            ("income_cert", 1), ("marksheet", 1), ("bonafide", 1),
            ("aadhaar", 1), ("bank_passbook", 1), ("photo", 1),
        ],
    },
    {
        "name": "Post-Matric Scholarship for Students with Disabilities (DEPwD)",
        "provider": "Department of Empowerment of Persons with Disabilities, MoSJE",
        "provider_type": "Government (Central)",
        "description": (
            "Covers compulsory non-refundable tuition/admission fees (within official ceilings), maintenance allowance, "
            "book allowance, and disability allowance for students with benchmark disability (>=40%)."
        ),
        "amount": None,
        "opens_on": None,
        "closes_on": None,
        "official_url": "https://scholarships.gov.in/public/schemeGuidelines/DEPDGuidelines_1.pdf",
        "application_url": "https://scholarships.gov.in/public/schemeGuidelines/DEPDGuidelines_1.pdf",
        "source_url": "https://scholarships.gov.in/public/schemeGuidelines/DEPDGuidelines_1.pdf",
        "application_status": "unknown",
        "eligibility_summary": (
            "Indian national with benchmark disability of 40% or more (valid UDID/Disability Certificate), "
            "studying in Class 11/12, ITI, Diploma, UG, or PG; annual family income not exceeding Rs. 2,50,000."
        ),
        "documents_note": "Valid UDID/Disability Certificate (>=40%) and Income Certificate are mandatory. Apply via NSP after reviewing guidelines PDF.",
        "source_note": "Verified from official NSP DEPwD Guidelines PDF on 2026-12-24. Check NSP for current-cycle dates.",
        "criteria": [
            ("is_disabled", "is_true", "", 1, "Must have a recognised benchmark disability (>=40%)"),
            ("annual_income", "lte", "250000", 1, "Family annual income must not exceed Rs. 2,50,000"),
        ],
        "documents": [
            ("disability_cert", 1), ("income_cert", 1), ("marksheet", 1), ("bonafide", 1),
            ("aadhaar", 1), ("bank_passbook", 1), ("fee_receipt", 1), ("photo", 1),
        ],
    },
    {
        "name": "Tamil Nadu Post-Matric Scholarship (BC / MBC / DNC)",
        "provider": "Backward Classes, MBC & Minorities Welfare Department, Govt. of Tamil Nadu",
        "provider_type": "Government (State)",
        "description": (
            "Reimbursement/waiver of tuition, special, and examination fees plus allowances for eligible "
            "BC, MBC, and DNC students of Tamil Nadu pursuing recognised higher education courses."
        ),
        "amount": None,
        "opens_on": None,
        "closes_on": None,
        "official_url": "https://www.bcw.tn.gov.in/",
        "application_url": "https://www.bcw.tn.gov.in/",
        "source_url": "https://www.bcw.tn.gov.in/",
        "application_status": "unknown",
        "eligibility_summary": (
            "Native/resident of Tamil Nadu belonging to recognised BC, MBC, or DNC community, "
            "enrolled in a recognised post-matric/college course; annual parental income up to Rs. 2,50,000."
        ),
        "documents_note": "Digital Community Certificate, current Income Certificate, Aadhaar-linked bank passbook, marksheet, and bonafide required.",
        "source_note": "Verified from Tamil Nadu BCW official department portal on 2026-12-24. Submit via college nodal officer / state portal.",
        "criteria": [
            ("state", "eq", "Tamil Nadu", 1, "Must be a resident of Tamil Nadu"),
            ("category", "in", "BC,MBC,OBC", 1, "Must belong to BC, MBC, or DNC community"),
            ("annual_income", "lte", "250000", 1, "Family annual income must not exceed Rs. 2,50,000"),
        ],
        "documents": [
            ("community_cert", 1), ("income_cert", 1), ("marksheet", 1), ("bonafide", 1),
            ("aadhaar", 1), ("bank_passbook", 1), ("fee_receipt", 1), ("photo", 1),
        ],
    },
    {
        "name": "Tamil Nadu Post-Matric Scholarship (SC / ST / SCC — UMIS)",
        "provider": "Adi Dravidar & Tribal Welfare Department, Govt. of Tamil Nadu",
        "provider_type": "Government (State)",
        "description": (
            "Covers compulsory non-refundable tuition/academic fees plus maintenance allowances via DBT "
            "for SC, SCA, ST, and SCC students of Tamil Nadu enrolled in post-matric and college courses."
        ),
        "amount": None,
        "opens_on": None,
        "closes_on": None,
        "official_url": "https://umis.tn.gov.in/",
        "application_url": "https://umis.tn.gov.in/",
        "source_url": "https://umis.tn.gov.in/",
        "application_status": "unknown",
        "eligibility_summary": (
            "Permanent resident of Tamil Nadu belonging to SC, SCA, ST, or SCC community, enrolled in a "
            "recognised college/professional course; annual family income not exceeding Rs. 2,50,000."
        ),
        "documents_note": "Valid digital Community Certificate, Income Certificate, UMIS ID, Aadhaar-seeded bank passbook, and fee receipt required.",
        "source_note": "Verified from Tamil Nadu UMIS official higher education portal on 2026-12-24. Processed through college/UMIS login.",
        "criteria": [
            ("state", "eq", "Tamil Nadu", 1, "Must be a resident of Tamil Nadu"),
            ("category", "in", "SC,ST", 1, "Must belong to SC, SCA, ST, or SCC community"),
            ("annual_income", "lte", "250000", 1, "Family annual income must not exceed Rs. 2,50,000"),
        ],
        "documents": [
            ("community_cert", 1), ("income_cert", 1), ("marksheet", 1), ("bonafide", 1),
            ("aadhaar", 1), ("bank_passbook", 1), ("fee_receipt", 1), ("photo", 1),
        ],
    },
    {
        "name": "Tamil Nadu First Graduate Tuition Fee Concession (UMIS)",
        "provider": "Directorate of Technical Education / Higher Education Dept., Govt. of Tamil Nadu",
        "provider_type": "Government (State)",
        "description": (
            "Tuition fee concession for Tamil Nadu students who are the first graduate in their family "
            "admitted to professional degree courses through government single-window counselling (e.g., TNEA). No income ceiling."
        ),
        "amount": None,
        "opens_on": None,
        "closes_on": None,
        "official_url": "https://umis.tn.gov.in/",
        "application_url": "https://umis.tn.gov.in/",
        "source_url": "https://umis.tn.gov.in/",
        "application_status": "unknown",
        "eligibility_summary": (
            "Tamil Nadu resident who is the first person in their family (parents and siblings) to pursue "
            "graduation, admitted via single-window counselling to an approved degree course. No income limit."
        ),
        "documents_note": "Digitally signed First Graduate e-Certificate (via Tahsildar / e-Sevai) and joint declaration are mandatory.",
        "source_note": "Verified from Tamil Nadu UMIS official portal on 2026-12-24. Apply via college / counselling verification.",
        "criteria": [
            ("state", "eq", "Tamil Nadu", 1, "Must be a resident of Tamil Nadu"),
            ("first_graduate", "is_true", "", 1, "Must be the first graduate in the family"),
            ("course", "in", "B.E.,B.Tech", 1, "Professional degree course via single-window counselling"),
        ],
        "documents": [
            ("first_grad_cert", 1), ("bonafide", 1), ("marksheet", 1),
            ("aadhaar", 1), ("fee_receipt", 1), ("photo", 1),
        ],
    },
]


def backup_db(db_path):
    backup_dir = os.path.join(os.path.dirname(db_path), "backups")
    os.makedirs(backup_dir, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dst_path = os.path.join(backup_dir, f"scholarship_before_verified_seed_{stamp}.db")
    src = sqlite3.connect(db_path)
    dst = sqlite3.connect(dst_path)
    with dst:
        src.backup(dst)
    dst.close()
    src.close()
    return dst_path


def seed_verified(db_path):
    conn = sqlite3.connect(db_path, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 30000")
    conn.execute("PRAGMA foreign_keys = ON")

    admin_row = conn.execute("SELECT id FROM users WHERE is_admin = 1 ORDER BY id LIMIT 1").fetchone()
    admin_id = admin_row["id"] if admin_row else None

    code_to_id = {r["code"]: r["id"] for r in conn.execute("SELECT id, code FROM document_types")}
    inserted, updated = 0, 0

    for item in VERIFIED_SCHOLARSHIPS:
        existing = conn.execute(
            "SELECT id FROM scholarships WHERE name = ? AND is_sample = 0",
            (item["name"],),
        ).fetchone()

        values = (
            item["name"], item["provider"], item["provider_type"], item["description"],
            item["amount"], item["opens_on"], item["closes_on"],
            item["official_url"], item["application_url"], item["source_url"],
            VERIFIED_DATE, admin_id, item["application_status"],
            item["eligibility_summary"], item["documents_note"],
            0, 1, item["source_note"], 1,
        )

        if existing:
            sid = existing["id"]
            conn.execute(
                """UPDATE scholarships SET
                       name=?, provider=?, provider_type=?, description=?,
                       amount=?, opens_on=?, closes_on=?,
                       official_url=?, application_url=?, source_url=?,
                       last_verified_on=?, verified_by=?, application_status=?,
                       eligibility_summary=?, documents_note=?,
                       is_sample=0, is_verified=1, source_note=?, is_active=1
                   WHERE id=?""",
                values + (sid,),
            )
            conn.execute("DELETE FROM eligibility_criteria WHERE scholarship_id=?", (sid,))
            conn.execute("DELETE FROM scholarship_documents WHERE scholarship_id=?", (sid,))
            updated += 1
        else:
            cur = conn.execute(
                """INSERT INTO scholarships (
                       name, provider, provider_type, description,
                       amount, opens_on, closes_on,
                       official_url, application_url, source_url,
                       last_verified_on, verified_by, application_status,
                       eligibility_summary, documents_note,
                       is_sample, is_verified, source_note, is_active
                   ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                values,
            )
            sid = cur.lastrowid
            inserted += 1

        for field, op, val, mandatory, desc in item["criteria"]:
            conn.execute(
                """INSERT INTO eligibility_criteria
                   (scholarship_id, field, operator, value, is_mandatory, description)
                   VALUES (?,?,?,?,?,?)""",
                (sid, field, op, val, mandatory, desc),
            )

        for code, mandatory in item["documents"]:
            if code in code_to_id:
                conn.execute(
                    """INSERT OR REPLACE INTO scholarship_documents
                       (scholarship_id, document_type_id, is_mandatory)
                       VALUES (?,?,?)""",
                    (sid, code_to_id[code], mandatory),
                )

    conn.commit()
    total_active = conn.execute("SELECT COUNT(*) FROM scholarships WHERE is_sample=0 AND is_active=1").fetchone()[0]
    sample_hidden = conn.execute("SELECT COUNT(*) FROM scholarships WHERE is_sample=1 AND is_active=0").fetchone()[0]
    users_kept = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    profiles_kept = conn.execute("SELECT COUNT(*) FROM student_profiles").fetchone()[0]
    conn.close()
    return inserted, updated, total_active, sample_hidden, users_kept, profiles_kept


if __name__ == "__main__":
    db_path = Config.DATABASE
    if not os.path.exists(db_path):
        raise SystemExit(f"Database not found at {db_path}")
    bkp = backup_db(db_path)
    print(f"Backup created: {bkp}")
    ins, upd, active, hidden, users, profiles = seed_verified(db_path)
    print(f"Verified scholarships inserted: {ins}, updated: {upd}")
    print(f"Active non-sample scholarships: {active} | Hidden legacy sample rows: {hidden}")
    print(f"Preserved users: {users} | Preserved student profiles: {profiles}")
