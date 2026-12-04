"""models/document_model.py - document types and each student's document status.
Used by the Document Analyzer (Phase 4) and the readiness service."""
from database.db import query_db, execute_db


def get_all_document_types():
    return query_db("SELECT * FROM document_types ORDER BY name")


def get_student_documents(user_id):
    """Return {document_type_id: 'available' | 'missing'} for this student."""
    rows = query_db("SELECT document_type_id, status FROM student_documents WHERE user_id = ?", (user_id,))
    return {r["document_type_id"]: r["status"] for r in rows}


def set_document_status(user_id, document_type_id, status):
    if status not in ("available", "missing"):
        raise ValueError("status must be 'available' or 'missing'")
    execute_db(
        """INSERT INTO student_documents (user_id, document_type_id, status)
           VALUES (?, ?, ?)
           ON CONFLICT(user_id, document_type_id)
           DO UPDATE SET status = excluded.status, updated_at = datetime('now')""",
        (user_id, document_type_id, status))


def save_uploaded_file(user_id, document_type_id, stored_filename, original_filename):
    """Record an upload and mark the document available (used in the optional upload feature)."""
    execute_db(
        """INSERT INTO student_documents (user_id, document_type_id, status, stored_filename, original_filename)
           VALUES (?, ?, 'available', ?, ?)
           ON CONFLICT(user_id, document_type_id)
           DO UPDATE SET status='available', stored_filename=excluded.stored_filename,
                         original_filename=excluded.original_filename, updated_at=datetime('now')""",
        (user_id, document_type_id, stored_filename, original_filename))
