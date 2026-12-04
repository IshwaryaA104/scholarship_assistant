"""models/scholarship_model.py - scholarships, eligibility_criteria and required documents.
Used by scholarship routes and by the eligibility/recommendation/readiness services (Phase 4)."""
from database.db import query_db, execute_db


def get_all_scholarships(active_only=True):
    sql = "SELECT * FROM scholarships"
    if active_only:
        sql += " WHERE is_active = 1"
    return query_db(sql + " ORDER BY closes_on ASC")


def get_scholarship(scholarship_id):
    return query_db("SELECT * FROM scholarships WHERE id = ?", (scholarship_id,), one=True)


def get_criteria(scholarship_id):
    return query_db("SELECT * FROM eligibility_criteria WHERE scholarship_id = ? ORDER BY id",
                    (scholarship_id,))


def get_required_documents(scholarship_id):
    return query_db(
        """SELECT dt.id AS document_type_id, dt.code, dt.name, dt.description, dt.how_to_get,
                  sd.is_mandatory
           FROM scholarship_documents sd
           JOIN document_types dt ON dt.id = sd.document_type_id
           WHERE sd.scholarship_id = ?
           ORDER BY sd.is_mandatory DESC, dt.name""",
        (scholarship_id,))


def add_scholarship(data):
    return execute_db(
        """INSERT INTO scholarships (name, provider, provider_type, description, amount,
               opens_on, closes_on, official_url, is_sample, is_verified, source_note)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (data["name"], data["provider"], data.get("provider_type"), data.get("description"),
         data.get("amount"), data.get("opens_on"), data.get("closes_on"), data.get("official_url"),
         data.get("is_sample", 1), data.get("is_verified", 0), data.get("source_note")))


def add_criterion(scholarship_id, field, operator, value, is_mandatory, description):
    return execute_db(
        """INSERT INTO eligibility_criteria
           (scholarship_id, field, operator, value, is_mandatory, description)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (scholarship_id, field, operator, value, is_mandatory, description))


def link_document(scholarship_id, document_type_id, is_mandatory=1):
    return execute_db(
        """INSERT OR REPLACE INTO scholarship_documents (scholarship_id, document_type_id, is_mandatory)
           VALUES (?, ?, ?)""", (scholarship_id, document_type_id, is_mandatory))


def count_scholarships():
    return query_db("SELECT COUNT(*) AS c FROM scholarships WHERE is_active = 1", one=True)["c"]
