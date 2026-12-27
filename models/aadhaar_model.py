"""models/aadhaar_model.py - Status-only Aadhaar verification tracking.

PRIVACY & COMPLIANCE:
- NEVER stores Aadhaar numbers.
- NEVER stores Aadhaar OTPs.
- Only records workflow status, optional authorized provider name, and transaction reference.
"""
from database.db import query_db, execute_db

VALID_STATUSES = ("not_started", "pending_provider", "verified", "failed")


def get_status(user_id):
    row = query_db(
        "SELECT * FROM aadhaar_verifications WHERE user_id = ?",
        (user_id,),
        one=True,
    )
    if row is None:
        return {
            "user_id": user_id,
            "status": "not_started",
            "provider_name": None,
            "provider_reference": None,
            "updated_at": None,
        }
    return dict(row)


def set_status(user_id, status, provider_name=None, provider_reference=None):
    if status not in VALID_STATUSES:
        raise ValueError("Invalid Aadhaar verification status")
    execute_db(
        """INSERT INTO aadhaar_verifications (user_id, status, provider_name, provider_reference, updated_at)
           VALUES (?, ?, ?, ?, datetime('now'))
           ON CONFLICT(user_id) DO UPDATE SET
               status = excluded.status,
               provider_name = excluded.provider_name,
               provider_reference = excluded.provider_reference,
               updated_at = datetime('now')""",
        (user_id, status, provider_name, provider_reference),
    )
