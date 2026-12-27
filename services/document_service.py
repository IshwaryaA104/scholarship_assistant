"""
services/document_service.py - Module 5: Document upload, OCR check, and verification.

Statuses:
    missing   - nothing uploaded
    available - legacy self-marked status (NOT verified)
    pending   - uploaded; awaiting admin or authorized issuer verification
    verified  - confirmed by an admin or authorized issuer API (NEVER by OCR alone)
    rejected  - rejected with a clear reason; student may re-upload

Only 'verified' documents count as fully ready in readiness calculations.
"""
import json
import os
import uuid

from flask import current_app
from werkzeug.utils import secure_filename

from database.db import query_db, execute_db
from models import document_model, notification_model
from services import ocr_service

VALID_LEGACY_STATUSES = ("available", "missing")

STATUS_META = {
    "verified":  {"label": "Verified", "tone": "success", "icon": "✅"},
    "pending":   {"label": "Verification Pending", "tone": "warning", "icon": "⏳"},
    "rejected":  {"label": "Rejected", "tone": "danger", "icon": "❌"},
    "available": {"label": "Self-marked (Unverified)", "tone": "warning", "icon": "📄"},
    "missing":   {"label": "Missing", "tone": "muted", "icon": "⬆️"},
}

VERIFICATION_SOURCE_LABELS = {
    "ocr_check": "Automated OCR text check (not official verification)",
    "admin": "Manual verification by administrator",
    "issuer_api": "Authorized issuer API verification",
}


def _rows(sql, args=()):
    return [dict(r) for r in query_db(sql, args)]


def _parse_findings(raw):
    if not raw:
        return None
    if isinstance(raw, dict):
        return raw
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return None


def _decorate_doc(d):
    status = d.get("status") or "missing"
    meta = STATUS_META.get(status, STATUS_META["missing"])
    d["status"] = status
    d["status_label"] = meta["label"]
    d["status_tone"] = meta["tone"]
    d["status_icon"] = meta["icon"]
    d["is_verified"] = status == "verified"
    d["has_file"] = bool(d.get("stored_filename"))
    d["verification_source_label"] = VERIFICATION_SOURCE_LABELS.get(d.get("verification_source"))
    d["findings"] = _parse_findings(d.get("ocr_findings"))
    return d


def list_documents(user_id):
    """Every document type with this student's upload & verification status."""
    rows = _rows(
        """
        SELECT dt.id, dt.code, dt.name, dt.description, dt.how_to_get,
               sd.id AS student_document_id,
               COALESCE(sd.status, 'missing') AS status,
               sd.stored_filename,
               sd.original_filename,
               sd.mime_type,
               sd.uploaded_at,
               sd.verification_source,
               sd.rejection_reason,
               sd.ocr_findings,
               sd.reviewed_at,
               sd.updated_at AS updated_at,
               (SELECT COUNT(*)
                  FROM scholarship_documents x
                  JOIN scholarships s
                    ON s.id = x.scholarship_id AND s.is_active = 1 AND s.is_sample = 0
                 WHERE x.document_type_id = dt.id) AS needed_by
          FROM document_types dt
          LEFT JOIN student_documents sd
                 ON sd.document_type_id = dt.id AND sd.user_id = ?
         ORDER BY dt.name
        """,
        (user_id,),
    )
    return [_decorate_doc(d) for d in rows]


def verified_type_ids(user_id):
    """Set of document_type ids verified by admin or authorized issuer API."""
    rows = query_db(
        "SELECT document_type_id FROM student_documents "
        "WHERE user_id = ? AND status = 'verified'",
        (user_id,),
    )
    return {r["document_type_id"] for r in rows}


def available_type_ids(user_id):
    """Compatibility helper: returns verified document_type ids."""
    return verified_type_ids(user_id)


def _student_doc_map(user_id):
    rows = _rows(
        """SELECT sd.*, dt.code, dt.name
           FROM student_documents sd
           JOIN document_types dt ON dt.id = sd.document_type_id
           WHERE sd.user_id = ?""",
        (user_id,),
    )
    return {r["document_type_id"]: _decorate_doc(r) for r in rows}


def set_status(user_id, document_type_id, status):
    """Legacy toggle for available/missing (never sets verified or overwrites uploaded/reviewed docs)."""
    if status not in VALID_LEGACY_STATUSES:
        return False
    exists = query_db(
        "SELECT id FROM document_types WHERE id = ?",
        (document_type_id,),
        one=True,
    )
    if exists is None:
        return False
    existing = document_model.get_student_document(user_id, document_type_id)
    if existing and (existing["stored_filename"] or existing["status"] in ("pending", "verified", "rejected")):
        return False
    document_model.set_document_status(user_id, document_type_id, status)
    return True


def _remove_old_file(stored_filename):
    if not stored_filename:
        return
    # Guard against path traversal: only delete bare filenames in UPLOAD_FOLDER
    safe = os.path.basename(stored_filename)
    path = os.path.join(current_app.config["UPLOAD_FOLDER"], safe)
    if os.path.isfile(path):
        try:
            os.remove(path)
        except OSError:
            pass


def upload_document(user_id, document_type_id, file_storage):
    """Validate, save, run optional OCR check, and store verification status.

    Returns (ok: bool, message: str, status: str | None).
    """
    doc_type = document_model.get_document_type(document_type_id)
    if doc_type is None:
        return False, "Invalid document type.", None

    if file_storage is None or not (file_storage.filename or "").strip():
        return False, "Please select a file to upload.", None

    original_raw = file_storage.filename
    ext = ocr_service.allowed_extension(original_raw)
    if not ext:
        return False, "Allowed file types are PDF, PNG, JPG, and JPEG.", None

    file_bytes = file_storage.read()
    max_len = current_app.config.get("MAX_CONTENT_LENGTH", 5 * 1024 * 1024)
    if len(file_bytes) > max_len:
        return False, f"File exceeds the maximum allowed size ({max_len // (1024 * 1024)} MB).", None

    ok, err = ocr_service.validate_file_content(file_bytes, ext)
    if not ok:
        return False, err, None

    upload_dir = current_app.config["UPLOAD_FOLDER"]
    os.makedirs(upload_dir, exist_ok=True)

    # Save with random UUID filename outside /static
    stored_filename = f"{uuid.uuid4().hex}.{ext}"
    filepath = os.path.join(upload_dir, stored_filename)
    with open(filepath, "wb") as f:
        f.write(file_bytes)

    # Clean up previous file (if replacing a pending/rejected/old upload)
    existing = document_model.get_student_document(user_id, document_type_id)
    old_filename = existing["stored_filename"] if existing else None

    display_name = secure_filename(original_raw) or f"{doc_type['code']}.{ext}"
    sha256_hash = ocr_service.compute_sha256(file_bytes)
    mime_type = ocr_service.mime_for_extension(ext)

    code_to_name = {r["code"]: r["name"] for r in document_model.get_all_document_types()}
    ocr_result = ocr_service.analyze_document(
        filepath,
        ext,
        expected_code=doc_type["code"],
        expected_name=doc_type["name"],
        doc_code_to_name=code_to_name,
    )

    # NEVER set 'verified' automatically from OCR
    status = ocr_result["suggested_status"]
    rejection_reason = ocr_result["rejection_reason"]
    findings = ocr_result["findings"]

    document_model.save_uploaded_document(
        user_id=user_id,
        document_type_id=document_type_id,
        stored_filename=stored_filename,
        original_filename=display_name[:200],
        mime_type=mime_type,
        file_sha256=sha256_hash,
        initial_status=status,
        verification_source="ocr_check",
        rejection_reason=rejection_reason,
        ocr_findings=findings,
    )

    if old_filename and old_filename != stored_filename:
        _remove_old_file(old_filename)

    if status == "rejected":
        return True, f"{doc_type['name']} was uploaded but rejected by automated check: {rejection_reason}", status

    msg = f"{doc_type['name']} uploaded. Status: Verification Pending."
    if findings.get("masked_aadhaar_warning"):
        msg += " Privacy tip: please upload a masked Aadhaar copy (first 8 digits hidden)."
    return True, msg, status


def resolve_file_for_user(doc_row_id, requester_user_id, is_admin=False):
    """Return (filepath, download_name, mime_type) if requester is authorized, else None."""
    row = document_model.get_document_by_id(doc_row_id)
    if row is None or not row["stored_filename"]:
        return None
    if not is_admin and row["user_id"] != requester_user_id:
        return None
    safe_name = os.path.basename(row["stored_filename"])
    filepath = os.path.join(current_app.config["UPLOAD_FOLDER"], safe_name)
    if not os.path.isfile(filepath):
        return None
    return filepath, row["original_filename"] or safe_name, row["mime_type"] or "application/octet-stream"


def admin_review(doc_row_id, decision, admin_user_id, rejection_reason=None):
    """Admin marks an uploaded document 'verified' or 'rejected'."""
    row = document_model.get_document_by_id(doc_row_id)
    if row is None:
        return False, "Document record not found."
    if decision not in ("verified", "rejected"):
        return False, "Invalid decision."
    reason = (rejection_reason or "").strip()
    if decision == "rejected" and not reason:
        return False, "Please provide a clear rejection reason so the student knows what to fix."

    document_model.review_document(
        doc_row_id=doc_row_id,
        status=decision,
        reviewer_id=admin_user_id,
        rejection_reason=reason if decision == "rejected" else None,
        source="admin",
    )

    if decision == "verified":
        notification_model.add_notification(
            row["user_id"],
            title=f"Document verified: {row['doc_name']}",
            message=f"Your uploaded {row['doc_name']} has been verified by an administrator.",
            kind="document",
        )
        return True, f"Marked '{row['doc_name']}' for {row['student_name']} as Verified."

    notification_model.add_notification(
        row["user_id"],
        title=f"Document rejected: {row['doc_name']}",
        message=f"Reason: {reason}. Please re-upload from My Documents.",
        kind="document",
    )
    return True, f"Marked '{row['doc_name']}' for {row['student_name']} as Rejected."


def list_admin_queue(status_filter="pending"):
    rows = [dict(r) for r in document_model.get_admin_review_queue(status_filter)]
    return [_decorate_doc(r) for r in rows]


def summary(user_id):
    """Counts for dashboard cards and the Documents page header."""
    docs = list_documents(user_id)
    total = len(docs)
    verified = sum(1 for d in docs if d["status"] == "verified")
    pending = sum(1 for d in docs if d["status"] == "pending")
    rejected = sum(1 for d in docs if d["status"] == "rejected")
    available = sum(1 for d in docs if d["status"] == "available")
    missing = sum(1 for d in docs if d["status"] == "missing")
    percent = round(verified * 100 / total) if total else 0
    return {
        "total": total,
        "verified": verified,
        "available": available,   # legacy self-marked unverified count
        "pending": pending,
        "rejected": rejected,
        "missing": missing,
        "percent": percent,
    }


def scholarship_document_report(user_id, scholarship_id):
    """Document verification readiness for one scholarship.

    Only 'verified' documents count as ready in the readiness percentage.
    """
    doc_map = _student_doc_map(user_id)
    required = _rows(
        """
        SELECT dt.id AS document_type_id, dt.code, dt.name, dt.how_to_get,
               sd.is_mandatory
          FROM scholarship_documents sd
          JOIN document_types dt ON dt.id = sd.document_type_id
         WHERE sd.scholarship_id = ?
         ORDER BY sd.is_mandatory DESC, dt.name
        """,
        (scholarship_id,),
    )
    for d in required:
        d["mandatory"] = bool(d["is_mandatory"])
        student_doc = doc_map.get(d["document_type_id"])
        status = student_doc["status"] if student_doc else "missing"
        d["status"] = status
        meta = STATUS_META.get(status, STATUS_META["missing"])
        d["status_label"] = meta["label"]
        d["status_tone"] = meta["tone"]
        d["status_icon"] = meta["icon"]
        d["rejection_reason"] = student_doc.get("rejection_reason") if student_doc else None
        d["verification_source_label"] = (
            student_doc.get("verification_source_label") if student_doc else None
        )

    mandatory = [d for d in required if d["mandatory"]]
    mandatory_verified = sum(1 for d in mandatory if d["status"] == "verified")
    mandatory_pending = sum(1 for d in mandatory if d["status"] == "pending")
    mandatory_rejected = sum(1 for d in mandatory if d["status"] == "rejected")
    percent = round(mandatory_verified * 100 / len(mandatory)) if mandatory else 100

    return {
        "documents": required,
        "missing": [d for d in required if d["status"] != "verified"],
        "missing_mandatory": [d for d in mandatory if d["status"] != "verified"],
        "pending": [d for d in required if d["status"] == "pending"],
        "rejected": [d for d in required if d["status"] == "rejected"],
        "mandatory_total": len(mandatory),
        "mandatory_ready": mandatory_verified,
        "mandatory_verified": mandatory_verified,
        "mandatory_pending": mandatory_pending,
        "mandatory_rejected": mandatory_rejected,
        "percent": percent,
        "all_ready": mandatory_verified == len(mandatory),
    }
