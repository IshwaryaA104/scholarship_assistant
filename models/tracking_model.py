"""models/tracking_model.py - application preparation status per student per scholarship."""
from database.db import query_db, execute_db

STATUSES = ("not_started", "preparing", "documents_ready", "applied")


def get_tracking(user_id):
    return query_db(
        """SELECT t.*, s.name AS scholarship_name, s.closes_on
           FROM application_tracking t JOIN scholarships s ON s.id = t.scholarship_id
           WHERE t.user_id = ? ORDER BY s.closes_on""", (user_id,))


def set_status(user_id, scholarship_id, status, notes=None):
    if status not in STATUSES:
        raise ValueError("invalid status")
    execute_db(
        """INSERT INTO application_tracking (user_id, scholarship_id, status, notes)
           VALUES (?, ?, ?, ?)
           ON CONFLICT(user_id, scholarship_id)
           DO UPDATE SET status = excluded.status,
                         notes = COALESCE(excluded.notes, application_tracking.notes),
                         updated_at = datetime('now')""",
        (user_id, scholarship_id, status, notes))


def status_counts(user_id):
    rows = query_db("SELECT status, COUNT(*) AS c FROM application_tracking WHERE user_id = ? GROUP BY status",
                    (user_id,))
    counts = {s: 0 for s in STATUSES}
    counts.update({r["status"]: r["c"] for r in rows})
    return counts
