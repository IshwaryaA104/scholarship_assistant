"""
init_db.py - Creates the SQLite database, loads SAMPLE scholarships/documents,
and adds demo student accounts for testing.

Usage:   python init_db.py            (creates database if missing, asks before overwriting)
         python init_db.py --reset    (recreate without asking)

Dates in the seed file are offsets from today, so deadlines are always meaningful in a demo.
"""
import json
import os
import sqlite3
import sys
from datetime import date, timedelta
from werkzeug.security import generate_password_hash
from config import Config


def load_json(name):
    with open(os.path.join(Config.SEED_DIR, name), "r", encoding="utf-8") as f:
        return json.load(f)


def build_database(db_path, schema_file=Config.SCHEMA_FILE, with_demo_users=True):
    if os.path.exists(db_path):
        os.remove(db_path)
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")
    with open(schema_file, "r", encoding="utf-8") as f:
        conn.executescript(f.read())

    # --- document types ---
    code_to_id = {}
    for d in load_json("documents_master.json"):
        cur = conn.execute("INSERT INTO document_types (code, name, description, how_to_get) VALUES (?,?,?,?)",
                           (d["code"], d["name"], d["description"], d["how_to_get"]))
        code_to_id[d["code"]] = cur.lastrowid

    # --- scholarships, criteria, required documents ---
    today = date.today()
    seed = load_json("scholarships_sample.json")
    for s in seed["scholarships"]:
        opens = (today + timedelta(days=s["opens_in_days"])).isoformat()
        closes = (today + timedelta(days=s["closes_in_days"])).isoformat()
        cur = conn.execute(
            """INSERT INTO scholarships (name, provider, provider_type, description, amount, opens_on,
                   closes_on, is_sample, is_verified, source_note)
               VALUES (?,?,?,?,?,?,?,1,0,?)""",
            (s["name"], s["provider"], s["provider_type"], s["description"], s["amount"], opens, closes,
             "SAMPLE DATA - fictional, for development/testing only"))
        sid = cur.lastrowid
        for c in s["criteria"]:
            conn.execute(
                """INSERT INTO eligibility_criteria (scholarship_id, field, operator, value, is_mandatory, description)
                   VALUES (?,?,?,?,?,?)""",
                (sid, c["field"], c["operator"], c["value"], c["is_mandatory"], c["description"]))
        for code, mandatory in s["documents"]:
            conn.execute("INSERT INTO scholarship_documents (scholarship_id, document_type_id, is_mandatory) VALUES (?,?,?)",
                         (sid, code_to_id[code], mandatory))

    if with_demo_users:
        add_demo_users(conn, code_to_id)

    conn.commit()
    conn.close()


def add_demo_users(conn, code_to_id):
    """Demo accounts. FOR TESTING ONLY - delete before any real deployment."""
    # 1) Well-prepared student
    uid = conn.execute("INSERT INTO users (full_name,email,password_hash) VALUES (?,?,?)",
                       ("Priya Sharma (Demo)", "priya@demo.test", generate_password_hash("Demo@1234"))).lastrowid
    conn.execute(
        """INSERT INTO student_profiles (user_id,gender,course,department,year_of_study,college_type,cgpa,
               annual_income,category,state,is_disabled,first_graduate,consent_given)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,1)""",
        (uid, "Female", "B.E.", "Computer Science (AI & ML)", 2, "Private", 8.4, 240000, "BC",
         "Tamil Nadu", 0, 1))
    for code in ("marksheet", "bonafide", "aadhaar", "bank_passbook", "photo"):
        conn.execute("INSERT INTO student_documents (user_id,document_type_id,status) VALUES (?,?,'available')",
                     (uid, code_to_id[code]))

    # 2) Student with an incomplete profile and few documents
    uid2 = conn.execute("INSERT INTO users (full_name,email,password_hash) VALUES (?,?,?)",
                        ("Arjun Kumar (Demo)", "arjun@demo.test", generate_password_hash("Demo@1234"))).lastrowid
    conn.execute(
        """INSERT INTO student_profiles (user_id,gender,course,department,year_of_study,college_type,cgpa,
               annual_income,category,state,is_disabled,first_graduate,consent_given)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,1)""",
        (uid2, "Male", "B.E.", "Mechanical", 3, "Government", 6.8, 180000, "SC",
         "Tamil Nadu", None, 0))
    for code in ("aadhaar", "bonafide"):
        conn.execute("INSERT INTO student_documents (user_id,document_type_id,status) VALUES (?,?,'available')",
                     (uid2, code_to_id[code]))

    # 3) Admin account
    conn.execute("INSERT INTO users (full_name,email,password_hash,is_admin) VALUES (?,?,?,1)",
                 ("Admin (Demo)", "admin@demo.test", generate_password_hash("Admin@1234")))


if __name__ == "__main__":
    path = Config.DATABASE
    if os.path.exists(path) and "--reset" not in sys.argv:
        if input(f"{path} exists. Delete and recreate it? (y/N): ").strip().lower() != "y":
            print("Cancelled. Existing database kept.")
            sys.exit(0)
    build_database(path)
    print(f"Database created at {path}")
    print("Demo logins (testing only):")
    print("  priya@demo.test / Demo@1234   (well-prepared student)")
    print("  arjun@demo.test / Demo@1234   (incomplete profile, few documents)")
    print("  admin@demo.test / Admin@1234  (admin)")
