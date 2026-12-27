"""models/document_model.py - document types, student uploads, and verification status.
Supports statuses: missing | available (legacy unverified) | pending | verified | rejected.
OCR NEVER sets 'verified' — only admin review or an authorized issuer API can."""
import json
from database.db import query_db, execute_db

ALL_STATUSES = ("missing", "available", "pending", "verified", "rejected")
VERIFICATION_SOURCES = ("ocr_check", "admin", "issuer_api")


def get_all_document_types():
    return query_db("SELECT * FROM document_types ORDER BY name")


def get_document_type(document_type_id):
    return query_db("SELECT * FROM document_types WHERE id = ?", (document_type_id,), one=True)


def get_student_documents(user_id):
    """Return {document_type_id: status} for this student."""
    rows = query_db(
        "SELECT document_type_id, status FROM student_documents WHERE user_id = ?",
        (user_id,),
    )
    return {r["document_type_id"]: r["status"] for r in rows}


def get_student_document(user_id, document_type_id):
    return query_db(
        """SELECT sd.*, dt.code, dt.name AS doc_name
           FROM student_documents sd
           JOIN document_types dt ON dt.id = sd.document_type_id
           WHERE sd.user_id = ? AND sd.document_type_id = ?""",
        (user_id, document_type_id),
        one=True,
    )


def get_document_by_id(doc_row_id):
    return query_db(
        """SELECT sd.*, dt.code, dt.name AS doc_name, u.full_name AS student_name, u.email AS student_email
           FROM student_documents sd
           JOIN document_types dt ON dt.id = sd.document_type_id
           JOIN users u ON u.id = sd.user_id
           WHERE sd.id = ?""",
        (doc_row_id,),
        one=True,
    )


def set_document_status(user_id, document_type_id, status):
    """Legacy status update (allows only 'available' or 'missing', never 'verified')."""
    if status not in ("available", "missing"):
        raise ValueError("Direct status update only allows 'available' or 'missing'")
    execute_db(
        """INSERT INTO student_documents (user_id, document_type_id, status, updated_at)
           VALUES (?, ?, ?, datetime('now'))
           ON CONFLICT(user_id, document_type_id)
           DO UPDATE SET status = excluded.status, updated_at = datetime('now')""",
        (user_id, document_type_id, status),
    )


def save_uploaded_document(
    user_id,
    document_type_id,
    stored_filename,
    original_filename,
    mime_type,
    file_sha256,
    initial_status="pending",
    verification_source="ocr_check",
    rejection_reason=None,
    ocr_findings=None,
):
    """Store an uploaded document record. NEVER sets status='verified'."""
    if initial_status not in ("pending", "rejected"):
        raise ValueError("Upload initial_status must be 'pending' or 'rejected'")
    findings_json = json.dumps(ocr_findings) if isinstance(ocr_findings, dict) else ocr_findings
    execute_db(
        """INSERT INTO student_documents (
               user_id, document_type_id, status, stored_filename, original_filename,
               mime_type, file_sha256, uploaded_at, verification_source,
               rejection_reason, ocr_findings, reviewed_by, reviewed_at, updated_at
           )
           VALUES (?, ?, ?, ?, ?, ?, ?, datetime('now'), ?, ?, ?, NULL, NULL, datetime('now'))
           ON CONFLICT(user_id, document_type_id) DO UPDATE SET
               status = excluded.status,
               stored_filename = excluded.stored_filename,
               original_filename = excluded.original_filename,
               mime_type = excluded.mime_type,
               file_sha256 = excluded.file_sha256,
               uploaded_at = datetime('now'),
               verification_source = excluded.verification_source,
               rejection_reason = excluded.rejection_reason,
               ocr_findings = excluded.ocr_findings,
               reviewed_by = NULL,
               reviewed_at = NULL,
               updated_at = datetime('now')""",
        (
            user_id,
            document_type_id,
            initial_status,
            stored_filename,
            original_filename,
            mime_type,
            file_sha256,
            verification_source,
            rejection_reason,
            findings_json,
        ),
    )


def review_document(doc_row_id, status, reviewer_id, rejection_reason=None, source="admin"):
    """Admin or authorized issuer API decision: 'verified' or 'rejected'."""
    if status not in ("verified", "rejected"):
        raise ValueError("Review status must be 'verified' or 'rejected'")
    if source not in ("admin", "issuer_api"):
        raise ValueError("Review source must be 'admin' or 'issuer_api'")
    reason = (rejection_reason or "").strip()[:500] or None if status == "rejected" else None
    execute_db(
        """UPDATE student_documents
           SET status = ?, verification_source = ?, rejection_reason = ?,
               reviewed_by = ?, reviewed_at = datetime('now'), updated_at = datetime('now')
           WHERE id = ?""",
        (status, source, reason, reviewer_id, doc_row_id),
    )


def get_admin_review_queue(status_filter="pending"):
    """Uploaded student documents for admin review."""
    sql = """
        SELECT sd.*, dt.code, dt.name AS doc_name,
               u.full_name AS student_name, u.email AS student_email,
               ru.full_name AS reviewer_name
        FROM student_documents sd
        JOIN document_types dt ON dt.id = sd.document_type_id
        JOIN users u ON u.id = sd.user_id
        LEFT JOIN users ru ON ru.id = sd.reviewed_by
        WHERE sd.stored_filename IS NOT NULL
    """
    args = []
    if status_filter in ("pending", "verified", "rejected"):
        sql += " AND sd.status = ?"
        args.append(status_filter)
    sql += """
        ORDER BY
            CASE sd.status WHEN 'pending' THEN 0 WHEN 'rejected' THEN 1 WHEN 'verified' THEN 2 ELSE 3 END,
            sd.uploaded_at DESC, sd.updated_at DESC
    """
    return query_db(sql, tuple(args))


def admin_document_counts():
    row = query_db(
        """SELECT
               SUM(CASE WHEN stored_filename IS NOT NULL AND status = 'pending' THEN 1 ELSE 0 END) AS pending,
               SUM(CASE WHEN stored_filename IS NOT NULL AND status = 'verified' THEN 1 ELSE 0 END) AS verified,
               SUM(CASE WHEN stored_filename IS NOT NULL AND status = 'rejected' THEN 1 ELSE 0 END) AS rejected,
               SUM(CASE WHEN stored_filename IS NOT NULL THEN 1 ELSE 0 END) AS total_uploaded
           FROM student_documents""",
        one=True,
    )
    return {
        "pending": row["pending"] or 0,
        "verified": row["verified"] or 0,
        "rejected": row["rejected"] or 0,
        "total_uploaded": row["total_uploaded"] or 0,
    }
