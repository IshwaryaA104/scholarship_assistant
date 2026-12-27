"""
database/db.py - SQLite connection helpers and automatic non-destructive initialization.
One connection per request is stored on Flask's `g` and closed automatically.
Every model file imports query_db / execute_db from here.
"""
import json
import logging
import os
import sqlite3
import threading
import time

from flask import current_app, g
from werkzeug.security import generate_password_hash

logger = logging.getLogger(__name__)
_init_lock = threading.Lock()

REQUIRED_TABLES = (
    "users",
    "student_profiles",
    "scholarships",
    "eligibility_criteria",
    "document_types",
    "scholarship_documents",
    "student_documents",
    "aadhaar_verifications",
    "scholarship_recommendations",
    "application_tracking",
    "notifications",
)


def _connect(db_path):
    conn = sqlite3.connect(db_path, timeout=30.0)
    conn.row_factory = sqlite3.Row            # rows behave like dicts
    conn.execute("PRAGMA busy_timeout = 30000")
    conn.execute("PRAGMA foreign_keys = ON")   # enforce relationships
    return conn


def _ensure_parent_dir(db_path):
    if db_path and db_path != ":memory:":
        parent = os.path.dirname(os.path.abspath(db_path))
        if parent:
            os.makedirs(parent, exist_ok=True)


def _missing_tables(conn):
    existing = {
        row[0]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    return [name for name in REQUIRED_TABLES if name not in existing]


def ensure_db_initialized(
    db_path,
    schema_file,
    seed_dir=None,
    auto_seed_scholarships=False,
    admin_email=None,
    admin_password=None,
    admin_name="Administrator",
    min_password_length=8,
):
    """Idempotently create missing tables and seed required reference data.

    - NEVER drops tables or deletes existing rows.
    - Safe to run at startup and safe if multiple Gunicorn workers boot together.
    - Seeds master document types with INSERT OR IGNORE.
    - Optionally seeds verified official scholarships ONLY when no non-sample
      scholarships exist yet.
    - Optionally creates an initial admin account from env vars ONLY if missing.
    """
    if not db_path or db_path == ":memory:":
        return

    with _init_lock:
        _ensure_parent_dir(db_path)

        last_err = None
        for attempt in range(3):
            conn = None
            try:
                conn = _connect(db_path)
                try:
                    conn.execute("PRAGMA journal_mode = WAL")
                except sqlite3.OperationalError:
                    pass

                # Run schema.sql only when any required table is missing
                # (schema.sql uses CREATE TABLE/INDEX IF NOT EXISTS, so it is non-destructive).
                if _missing_tables(conn):
                    with open(schema_file, "r", encoding="utf-8") as f:
                        conn.executescript(f.read())
                    conn.execute("PRAGMA foreign_keys = ON")
                    logger.info("Initialized SQLite schema at %s", db_path)

                # Ensure master document types exist (never overwrites existing rows)
                if seed_dir:
                    docs_file = os.path.join(seed_dir, "documents_master.json")
                    if os.path.isfile(docs_file):
                        with open(docs_file, "r", encoding="utf-8") as f:
                            docs = json.load(f)
                        for d in docs:
                            conn.execute(
                                """INSERT OR IGNORE INTO document_types
                                   (code, name, description, how_to_get)
                                   VALUES (?, ?, ?, ?)""",
                                (d["code"], d["name"], d["description"], d["how_to_get"]),
                            )

                # Optional admin account bootstrap from environment variables (never hardcoded)
                if admin_email and admin_password:
                    email_clean = admin_email.strip().lower()
                    if "@" in email_clean and len(admin_password) >= min_password_length:
                        existing_admin = conn.execute(
                            "SELECT id FROM users WHERE email = ?", (email_clean,)
                        ).fetchone()
                        if existing_admin is None:
                            conn.execute(
                                """INSERT INTO users (full_name, email, password_hash, is_admin)
                                   VALUES (?, ?, ?, 1)""",
                                ((admin_name or "Administrator").strip(),
                                 email_clean,
                                 generate_password_hash(admin_password)),
                            )
                            logger.info("Bootstrapped admin account for %s", email_clean)

                conn.commit()

                # Seed verified official scholarships ONLY when DB has zero non-sample records
                should_seed_scholarships = False
                if auto_seed_scholarships:
                    count = conn.execute(
                        "SELECT COUNT(*) FROM scholarships WHERE is_sample = 0"
                    ).fetchone()[0]
                    should_seed_scholarships = count == 0

                conn.close()
                conn = None

                if should_seed_scholarships:
                    from seed_verified_scholarships import seed_verified
                    ins, upd, active, _, _, _ = seed_verified(db_path)
                    logger.info(
                        "Auto-seeded verified scholarships: inserted=%d updated=%d active=%d",
                        ins, upd, active,
                    )
                return
            except sqlite3.OperationalError as exc:
                last_err = exc
                if conn is not None:
                    conn.close()
                if "locked" in str(exc).lower() and attempt < 2:
                    time.sleep(0.5 * (attempt + 1))
                    continue
                raise
            finally:
                if conn is not None:
                    conn.close()

        if last_err is not None:
            raise last_err


def _ensure_from_app(app):
    """Run non-destructive initialization using settings from a Flask app."""
    is_testing = bool(app.config.get("TESTING", False))
    ensure_db_initialized(
        db_path=app.config["DATABASE"],
        schema_file=app.config["SCHEMA_FILE"],
        seed_dir=app.config.get("SEED_DIR"),
        auto_seed_scholarships=(
            not is_testing and bool(app.config.get("AUTO_SEED_SCHOLARSHIPS", True))
        ),
        admin_email=None if is_testing else app.config.get("ADMIN_EMAIL"),
        admin_password=None if is_testing else app.config.get("ADMIN_PASSWORD"),
        admin_name=app.config.get("ADMIN_NAME", "Administrator"),
        min_password_length=app.config.get("MIN_PASSWORD_LENGTH", 8),
    )


def get_db():
    if "db" not in g:
        db_path = current_app.config["DATABASE"]
        if db_path != ":memory:" and not os.path.exists(db_path):
            _ensure_from_app(current_app)
        else:
            _ensure_parent_dir(db_path)
        g.db = _connect(db_path)
    return g.db


def close_db(e=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def query_db(sql, args=(), one=False):
    """SELECT helper. Always pass values via `args` (parameterised -> no SQL injection)."""
    cur = get_db().execute(sql, args)
    rows = cur.fetchall()
    cur.close()
    return (rows[0] if rows else None) if one else rows


def execute_db(sql, args=()):
    """INSERT/UPDATE/DELETE helper. Commits and returns the last row id."""
    db = get_db()
    cur = db.execute(sql, args)
    db.commit()
    last_id = cur.lastrowid
    cur.close()
    return last_id


def init_schema(db_path, schema_file):
    """Create all tables from schema.sql (used by init_db.py and tests)."""
    _ensure_parent_dir(db_path)
    conn = sqlite3.connect(db_path, timeout=30.0)
    with open(schema_file, "r", encoding="utf-8") as f:
        conn.executescript(f.read())
    conn.commit()
    conn.close()


def init_app(app):
    # Guarantee schema & reference data exist immediately on startup (e.g. Gunicorn on Render)
    if not app.config.get("TESTING", False) and app.config.get("DATABASE") != ":memory:":
        _ensure_from_app(app)
    app.teardown_appcontext(close_db)
