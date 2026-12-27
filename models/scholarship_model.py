"""models/scholarship_model.py - scholarships, eligibility_criteria and required documents.
Student-facing queries strictly exclude sample/fictional records (is_sample = 1).
Admin functions manage verified official scholarship records (e.g., from NSP)."""
from database.db import query_db, execute_db

APPLICATION_STATUSES = ("open", "upcoming", "closed", "unknown")


def get_all_scholarships(active_only=True, exclude_sample=True, verified_only=False):
    conditions = []
    if active_only:
        conditions.append("is_active = 1")
    if exclude_sample:
        conditions.append("is_sample = 0")
    if verified_only:
        conditions.append("is_verified = 1")
    sql = "SELECT * FROM scholarships"
    if conditions:
        sql += " WHERE " + " AND ".join(conditions)
    return query_db(sql + " ORDER BY CASE WHEN closes_on IS NULL OR closes_on = '' THEN 1 ELSE 0 END, closes_on ASC, name ASC")


def get_admin_scholarships():
    """All scholarships for admin management (including inactive/sample clearly labelled)."""
    return query_db(
        """SELECT s.*, u.full_name AS verified_by_name
           FROM scholarships s
           LEFT JOIN users u ON u.id = s.verified_by
           ORDER BY s.is_sample ASC, s.is_active DESC, s.is_verified DESC,
                    CASE WHEN s.closes_on IS NULL OR s.closes_on = '' THEN 1 ELSE 0 END,
                    s.closes_on ASC, s.name ASC"""
    )


def get_scholarship(scholarship_id, include_sample=False):
    if include_sample:
        return query_db("SELECT * FROM scholarships WHERE id = ?", (scholarship_id,), one=True)
    return query_db("SELECT * FROM scholarships WHERE id = ? AND is_sample = 0", (scholarship_id,), one=True)


def get_criteria(scholarship_id):
    return query_db(
        "SELECT * FROM eligibility_criteria WHERE scholarship_id = ? ORDER BY id",
        (scholarship_id,),
    )


def get_required_documents(scholarship_id):
    return query_db(
        """SELECT dt.id AS document_type_id, dt.code, dt.name, dt.description, dt.how_to_get,
                  sd.is_mandatory
           FROM scholarship_documents sd
           JOIN document_types dt ON dt.id = sd.document_type_id
           WHERE sd.scholarship_id = ?
           ORDER BY sd.is_mandatory DESC, dt.name""",
        (scholarship_id,),
    )


def add_scholarship(data):
    app_status = data.get("application_status") or "unknown"
    if app_status not in APPLICATION_STATUSES:
        app_status = "unknown"
    return execute_db(
        """INSERT INTO scholarships (
               name, provider, provider_type, description, amount,
               opens_on, closes_on, official_url, application_url, source_url,
               last_verified_on, verified_by, application_status,
               eligibility_summary, documents_note,
               is_sample, is_verified, source_note, is_active
           ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            data["name"],
            data["provider"],
            data.get("provider_type"),
            data.get("description"),
            data.get("amount"),
            data.get("opens_on"),
            data.get("closes_on"),
            data.get("official_url"),
            data.get("application_url"),
            data.get("source_url"),
            data.get("last_verified_on"),
            data.get("verified_by"),
            app_status,
            data.get("eligibility_summary"),
            data.get("documents_note"),
            int(bool(data.get("is_sample", 0))),
            int(bool(data.get("is_verified", 0))),
            data.get("source_note"),
            int(bool(data.get("is_active", 1))),
        ),
    )


def update_scholarship(scholarship_id, data):
    app_status = data.get("application_status") or "unknown"
    if app_status not in APPLICATION_STATUSES:
        app_status = "unknown"
    execute_db(
        """UPDATE scholarships SET
               name = ?, provider = ?, provider_type = ?, description = ?, amount = ?,
               opens_on = ?, closes_on = ?, official_url = ?, application_url = ?, source_url = ?,
               last_verified_on = ?, verified_by = ?, application_status = ?,
               eligibility_summary = ?, documents_note = ?,
               is_sample = 0, is_verified = ?, source_note = ?, is_active = ?
           WHERE id = ?""",
        (
            data["name"],
            data["provider"],
            data.get("provider_type"),
            data.get("description"),
            data.get("amount"),
            data.get("opens_on"),
            data.get("closes_on"),
            data.get("official_url"),
            data.get("application_url"),
            data.get("source_url"),
            data.get("last_verified_on"),
            data.get("verified_by"),
            app_status,
            data.get("eligibility_summary"),
            data.get("documents_note"),
            int(bool(data.get("is_verified", 0))),
            data.get("source_note"),
            int(bool(data.get("is_active", 1))),
            scholarship_id,
        ),
    )


def set_scholarship_active(scholarship_id, is_active):
    execute_db(
        "UPDATE scholarships SET is_active = ? WHERE id = ?",
        (1 if is_active else 0, scholarship_id),
    )


def delete_scholarship(scholarship_id):
    execute_db("DELETE FROM scholarships WHERE id = ?", (scholarship_id,))


def add_criterion(scholarship_id, field, operator, value, is_mandatory, description):
    return execute_db(
        """INSERT INTO eligibility_criteria
           (scholarship_id, field, operator, value, is_mandatory, description)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (scholarship_id, field, operator, value, int(bool(is_mandatory)), description),
    )


def delete_criterion(criterion_id, scholarship_id):
    execute_db(
        "DELETE FROM eligibility_criteria WHERE id = ? AND scholarship_id = ?",
        (criterion_id, scholarship_id),
    )


def link_document(scholarship_id, document_type_id, is_mandatory=1):
    return execute_db(
        """INSERT OR REPLACE INTO scholarship_documents (scholarship_id, document_type_id, is_mandatory)
           VALUES (?, ?, ?)""",
        (scholarship_id, document_type_id, int(bool(is_mandatory))),
    )


def replace_required_documents(scholarship_id, doc_entries):
    """doc_entries: list of (document_type_id, is_mandatory)."""
    execute_db("DELETE FROM scholarship_documents WHERE scholarship_id = ?", (scholarship_id,))
    for doc_type_id, is_mandatory in doc_entries:
        link_document(scholarship_id, doc_type_id, is_mandatory)


def count_scholarships(verified_only=False):
    sql = "SELECT COUNT(*) AS c FROM scholarships WHERE is_active = 1 AND is_sample = 0"
    if verified_only:
        sql += " AND is_verified = 1"
    return query_db(sql, one=True)["c"]


def count_hidden_sample():
    return query_db(
        "SELECT COUNT(*) AS c FROM scholarships WHERE is_sample = 1",
        one=True,
    )["c"]


def admin_counts():
    row = query_db(
        """SELECT
               SUM(CASE WHEN is_sample = 0 AND is_active = 1 AND is_verified = 1 THEN 1 ELSE 0 END) AS verified_active,
               SUM(CASE WHEN is_sample = 0 AND is_active = 1 AND is_verified = 0 THEN 1 ELSE 0 END) AS unverified_active,
               SUM(CASE WHEN is_sample = 1 THEN 1 ELSE 0 END) AS sample_rows,
               COUNT(*) AS total
           FROM scholarships""",
        one=True,
    )
    return {
        "verified_active": row["verified_active"] or 0,
        "unverified_active": row["unverified_active"] or 0,
        "sample_rows": row["sample_rows"] or 0,
        "total": row["total"] or 0,
    }
