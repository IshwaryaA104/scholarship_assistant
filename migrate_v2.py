"""
migrate_v2.py - Upgrades an existing database to the "verified data + document
verification" version WITHOUT losing data.

Usage (from the project root, with Flask stopped):
    python migrate_v2.py                  # backup, upgrade, hide sample scholarships
    python migrate_v2.py --purge-sample   # same, but permanently delete sample scholarships

What it does
  1. Backs up the database to database/backups/.
  2. Adds verification columns to `scholarships`.
  3. Rebuilds `student_documents` with verification statuses (existing rows are kept).
  4. Creates `aadhaar_verifications` (status only; no Aadhaar number or OTP is stored).
  5. Hides (or deletes) sample scholarships and clears their cached recommendations.

Safe to run more than once.
"""
import argparse
import os
import sqlite3
import sys
from datetime import datetime

from config import Config

# --- New columns on `scholarships` -------------------------------------------
NEW_SCHOLARSHIP_COLUMNS = [
    ("application_url", "TEXT"),                    # official page where students apply
    ("source_url", "TEXT"),                         # official page the details were taken from
    ("last_verified_on", "TEXT"),                   # YYYY-MM-DD, set by an admin
    ("verified_by", "INTEGER"),                     # users.id of the admin who verified it
    ("application_status", "TEXT DEFAULT 'unknown'"),  # open | upcoming | closed | unknown
    ("eligibility_summary", "TEXT"),                # official eligibility text as published
    ("documents_note", "TEXT"),                     # official note about documents
]

STUDENT_DOCUMENTS_NEW = """
CREATE TABLE student_documents_new (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id             INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    document_type_id    INTEGER NOT NULL REFERENCES document_types(id) ON DELETE CASCADE,
    -- missing   : nothing uploaded
    -- available : student ticked "I have it" (legacy, not verified)
    -- pending   : uploaded, waiting for verification
    -- verified  : confirmed by an admin or a real issuer API (never by OCR alone)
    -- rejected  : see rejection_reason; student can upload again
    status              TEXT NOT NULL DEFAULT 'missing'
                        CHECK (status IN ('missing','available','pending','verified','rejected')),
    stored_filename     TEXT,
    original_filename   TEXT,
    mime_type           TEXT,
    file_sha256         TEXT,
    uploaded_at         TEXT,
    verification_source TEXT
                        CHECK (verification_source IN ('ocr_check','admin','issuer_api')
                               OR verification_source IS NULL),
    rejection_reason    TEXT,
    ocr_findings        TEXT,                        -- JSON: flags only, not the raw text
    reviewed_by         INTEGER REFERENCES users(id) ON DELETE SET NULL,
    reviewed_at         TEXT,
    updated_at          TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (user_id, document_type_id)
)
"""

AADHAAR_TABLE = """
CREATE TABLE IF NOT EXISTS aadhaar_verifications (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id            INTEGER NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
    -- This table stores STATUS ONLY. No Aadhaar number, no OTP, ever.
    status             TEXT NOT NULL DEFAULT 'not_started'
                       CHECK (status IN ('not_started','pending_provider','verified','failed')),
    provider_name      TEXT,                         -- filled only if a real provider is integrated
    provider_reference TEXT,                         -- provider's transaction id (not Aadhaar data)
    updated_at         TEXT NOT NULL DEFAULT (datetime('now'))
)
"""


def column_names(conn, table):
    return [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]


def table_exists(conn, table):
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
    return row is not None


def backup_database(db_path):
    backup_dir = os.path.join(os.path.dirname(db_path), "backups")
    os.makedirs(backup_dir, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = os.path.join(backup_dir, f"scholarship_{stamp}.db")
    src = sqlite3.connect(db_path)
    dst = sqlite3.connect(backup_path)
    with dst:
        src.backup(dst)
    dst.close()
    src.close()
    return backup_path


def upgrade_scholarships(conn):
    existing = column_names(conn, "scholarships")
    added = []
    for name, ddl in NEW_SCHOLARSHIP_COLUMNS:
        if name not in existing:
            conn.execute(f"ALTER TABLE scholarships ADD COLUMN {name} {ddl}")
            added.append(name)
    return added


def upgrade_student_documents(conn):
    """Rebuild the table (SQLite cannot change a CHECK rule in place). Rows are kept."""
    if "verification_source" in column_names(conn, "student_documents"):
        return False
    conn.execute("DROP TABLE IF EXISTS student_documents_new")
    conn.execute(STUDENT_DOCUMENTS_NEW)
    conn.execute(
        """INSERT INTO student_documents_new
               (id, user_id, document_type_id, status, stored_filename,
                original_filename, updated_at)
           SELECT id, user_id, document_type_id, status, stored_filename,
                  original_filename, updated_at
           FROM student_documents""")
    conn.execute("DROP TABLE student_documents")
    conn.execute("ALTER TABLE student_documents_new RENAME TO student_documents")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_student_docs_user "
                 "ON student_documents(user_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_student_docs_status "
                 "ON student_documents(user_id, status)")
    return True


def handle_sample_scholarships(conn, purge):
    ids = [r[0] for r in conn.execute("SELECT id FROM scholarships WHERE is_sample = 1")]
    if not ids:
        return 0, "none found"
    marks = ",".join("?" * len(ids))
    if purge:
        # Foreign keys are ON, so criteria, document links, cached recommendations,
        # tracking rows are deleted too; notifications keep the row (scholarship_id -> NULL).
        conn.execute(f"DELETE FROM scholarships WHERE id IN ({marks})", ids)
        return len(ids), "deleted permanently"
    conn.execute(f"UPDATE scholarships SET is_active = 0 WHERE id IN ({marks})", ids)
    conn.execute(f"DELETE FROM scholarship_recommendations WHERE scholarship_id IN ({marks})", ids)
    return len(ids), "hidden (is_active = 0)"


def main():
    parser = argparse.ArgumentParser(description="Upgrade the scholarship database (v2).")
    parser.add_argument("--purge-sample", action="store_true",
                        help="permanently delete sample scholarships instead of hiding them")
    args = parser.parse_args()

    db_path = Config.DATABASE
    if not os.path.exists(db_path):
        print(f"Database not found at: {db_path}")
        print("Run  python init_db.py  once first (only on a brand-new project), then re-run this.")
        sys.exit(1)

    print(f"Database: {db_path}")
    backup_path = backup_database(db_path)
    print(f"Backup created: {backup_path}")

    conn = sqlite3.connect(db_path)
    conn.isolation_level = None            # we control the transaction ourselves
    try:
        conn.execute("PRAGMA foreign_keys = OFF")   # needed while rebuilding a table
        conn.execute("BEGIN")

        added = upgrade_scholarships(conn)
        print("scholarships: added columns ->", ", ".join(added) if added else "already up to date")

        rebuilt = upgrade_student_documents(conn)
        print("student_documents:", "rebuilt with verification fields" if rebuilt else "already up to date")

        conn.execute(AADHAAR_TABLE)
        print("aadhaar_verifications: ready (status only, no Aadhaar data stored)")

        problems = conn.execute("PRAGMA foreign_key_check").fetchall()
        if problems:
            raise RuntimeError(f"Foreign key problems found: {problems[:3]}")
        conn.execute("COMMIT")

        conn.execute("PRAGMA foreign_keys = ON")    # ON again for the delete / cascade step
        conn.execute("BEGIN")
        count, how = handle_sample_scholarships(conn, args.purge_sample)
        conn.execute("COMMIT")
        print(f"Sample scholarships: {count} {how}")
    except Exception as exc:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        print(f"\nMigration FAILED and was rolled back: {exc}")
        print(f"Your data is safe. A backup is at: {backup_path}")
        sys.exit(1)
    finally:
        conn.close()

    # Summary the student can check
    check = sqlite3.connect(db_path)
    check.row_factory = sqlite3.Row
    print("\n--- Check ---")
    print("scholarships columns   :", ", ".join(column_names(check, "scholarships")))
    print("student_documents cols :", ", ".join(column_names(check, "student_documents")))
    total = check.execute("SELECT COUNT(*) FROM scholarships").fetchone()[0]
    active = check.execute("SELECT COUNT(*) FROM scholarships WHERE is_active = 1").fetchone()[0]
    docs = check.execute("SELECT COUNT(*) FROM student_documents").fetchone()[0]
    print(f"scholarships: {total} total, {active} active | student_documents rows kept: {docs}")
    check.close()
    print("\nDone. Start the app normally with:  python app.py")


if __name__ == "__main__":
    main()