"""
init_db.py - Creates a clean SQLite database (v2 schema) with master document types.

IMPORTANT:
- Sample/fictional scholarships are NOT loaded by this script.
- Use the Admin panel (/admin/scholarships) to add verified official records
  from the National Scholarship Portal (https://scholarships.gov.in/).
- Existing databases should be upgraded with `python migrate_v2.py` instead
  of running this script.

Usage:
    python init_db.py                        (creates DB if missing; asks before overwriting)
    python init_db.py --ensure               (non-destructive: create missing tables & master rows)
    python init_db.py --create-admin         (prompt to create an admin account)
    python init_db.py --reset --create-admin (recreate clean DB and prompt for admin)
"""
import getpass
import json
import os
import sqlite3
import sys

from werkzeug.security import generate_password_hash
from config import Config
from database.db import ensure_db_initialized


def load_json(name):
    with open(os.path.join(Config.SEED_DIR, name), "r", encoding="utf-8") as f:
        return json.load(f)


def build_database(db_path, schema_file=Config.SCHEMA_FILE):
    parent = os.path.dirname(os.path.abspath(db_path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    if os.path.exists(db_path):
        os.remove(db_path)

    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")
    with open(schema_file, "r", encoding="utf-8") as f:
        conn.executescript(f.read())

    # Master document types only (no fictional scholarship records)
    for d in load_json("documents_master.json"):
        conn.execute(
            "INSERT INTO document_types (code, name, description, how_to_get) VALUES (?,?,?,?)",
            (d["code"], d["name"], d["description"], d["how_to_get"]),
        )

    conn.commit()
    conn.close()


def create_admin_interactive(db_path):
    print("\nCreate Administrator Account:")
    name = input("  Full name: ").strip() or "Administrator"
    email = input("  Email: ").strip().lower()
    password = getpass.getpass("  Password (min 8 chars): ")
    if not email or "@" not in email:
        print("Skipped admin creation: invalid email.")
        return
    if len(password) < Config.MIN_PASSWORD_LENGTH:
        print(f"Skipped admin creation: password must be at least {Config.MIN_PASSWORD_LENGTH} characters.")
        return

    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            "INSERT INTO users (full_name, email, password_hash, is_admin) VALUES (?,?,?,1)",
            (name, email, generate_password_hash(password)),
        )
        conn.commit()
        print(f"Admin account created for {email}.")
    except sqlite3.IntegrityError:
        conn.execute("UPDATE users SET is_admin = 1 WHERE email = ?", (email,))
        conn.commit()
        print(f"Existing user {email} promoted to admin.")
    finally:
        conn.close()


if __name__ == "__main__":
    path = Config.DATABASE
    if "--ensure" in sys.argv:
        ensure_db_initialized(
            db_path=path,
            schema_file=Config.SCHEMA_FILE,
            seed_dir=Config.SEED_DIR,
            auto_seed_scholarships=Config.AUTO_SEED_SCHOLARSHIPS,
            admin_email=Config.ADMIN_EMAIL,
            admin_password=Config.ADMIN_PASSWORD,
            admin_name=Config.ADMIN_NAME,
            min_password_length=Config.MIN_PASSWORD_LENGTH,
        )
        print(f"Database verified and ready at {path} (existing data preserved).")
        if "--create-admin" in sys.argv:
            create_admin_interactive(path)
        sys.exit(0)

    if os.path.exists(path) and "--reset" not in sys.argv:
        answer = input(
            f"WARNING: {path} already exists!\n"
            "For upgrades, run `python migrate_v2.py` instead.\n"
            "Delete and recreate a completely EMPTY database? (y/N): "
        ).strip().lower()
        if answer != "y":
            print("Cancelled. Existing database kept.")
            sys.exit(0)

    build_database(path)
    print(f"Clean v2 database created at {path}")
    print("Master document types loaded. Zero sample scholarships were added.")
    if "--create-admin" in sys.argv:
        create_admin_interactive(path)
    else:
        print("Tip: run `python init_db.py --create-admin` or promote a user in SQLite to access /admin/.")
