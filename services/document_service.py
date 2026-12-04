"""
services/document_service.py - Module 5: document availability management.

A student marks each document type as "available" or "missing".
No file upload is needed: the student confirms what they already have.
Used by: routes/document_routes.py, readiness service, dashboard.
"""
from database.db import query_db, execute_db

VALID_STATUSES = ("available", "missing")


def _rows(sql, args=()):
    return [dict(r) for r in query_db(sql, args)]


def list_documents(user_id):
    """Every document type with this student's status (defaults to 'missing').

    Each item also has `needed_by`, the number of active scholarships that
    require that document.
    """
    return _rows(
        """
        SELECT dt.id, dt.code, dt.name, dt.description, dt.how_to_get,
               COALESCE(sd.status, 'missing') AS status,
               sd.updated_at AS updated_at,
               (SELECT COUNT(*)
                  FROM scholarship_documents x
                  JOIN scholarships s ON s.id = x.scholarship_id AND s.is_active = 1
                 WHERE x.document_type_id = dt.id) AS needed_by
          FROM document_types dt
          LEFT JOIN student_documents sd
                 ON sd.document_type_id = dt.id AND sd.user_id = ?
         ORDER BY dt.name
        """,
        (user_id,),
    )


def available_type_ids(user_id):
    """Set of document_type ids the student has marked as available."""
    rows = query_db(
        "SELECT document_type_id FROM student_documents "
        "WHERE user_id = ? AND status = 'available'",
        (user_id,),
    )
    return {r["document_type_id"] for r in rows}


def set_status(user_id, document_type_id, status):
    """Mark one document as available or missing.

    Returns True if saved, False if the status or the document type is invalid.
    """
    if status not in VALID_STATUSES:
        return False
    exists = query_db("SELECT id FROM document_types WHERE id = ?",
                      (document_type_id,), one=True)
    if exists is None:
        return False
    execute_db(
        """
        INSERT INTO student_documents (user_id, document_type_id, status, updated_at)
        VALUES (?, ?, ?, datetime('now'))
        ON CONFLICT(user_id, document_type_id)
        DO UPDATE SET status = excluded.status, updated_at = datetime('now')
        """,
        (user_id, document_type_id, status),
    )
    return True


def summary(user_id):
    """Counts for dashboard cards and the page header."""
    docs = list_documents(user_id)
    total = len(docs)
    available = sum(1 for d in docs if d["status"] == "available")
    percent = round(available * 100 / total) if total else 0
    return {"total": total, "available": available,
            "missing": total - available, "percent": percent}


def scholarship_document_report(user_id, scholarship_id):
    """Document readiness for one scholarship.

    Returns a dict with the required documents (each marked available or
    missing), counts, and a mandatory-only readiness percentage.
    """
    owned = available_type_ids(user_id)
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
        d["status"] = "available" if d["document_type_id"] in owned else "missing"

    mandatory = [d for d in required if d["mandatory"]]
    mandatory_ready = sum(1 for d in mandatory if d["status"] == "available")
    percent = round(mandatory_ready * 100 / len(mandatory)) if mandatory else 100

    return {
        "documents": required,
        "missing": [d for d in required if d["status"] == "missing"],
        "missing_mandatory": [d for d in mandatory if d["status"] == "missing"],
        "mandatory_total": len(mandatory),
        "mandatory_ready": mandatory_ready,
        "percent": percent,
        "all_ready": mandatory_ready == len(mandatory),
    }