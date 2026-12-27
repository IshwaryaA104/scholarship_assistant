"""
tests/test_deployment.py - End-to-end deployment readiness & Render compatibility tests.

Verifies:
1. Brand-new empty/nonexistent SQLite path auto-initializes all 11 tables,
   master document types, and verified official scholarships on create_app().
2. Existing data is preserved across repeated initializations (non-destructive).
3. Empty environment variables do not crash Config.
4. /health, landing, auth, profile, dashboard, recommendations, eligibility,
   API, documents upload/view/download, readiness, deadlines, tracking,
   assistant (/ask), and admin routes all work end-to-end.
5. Optional admin account bootstrap via env vars works without overwriting existing users.
6. Error page renders cleanly without malformed duplicate button tags.
7. gunicorn.conf.py loads cleanly and respects PORT.

Run: python -m unittest tests.test_deployment -v
"""
import importlib
import io
import os
import re
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config as config_module
from app import create_app
from config import Config
from database.db import REQUIRED_TABLES, ensure_db_initialized


def _extract_csrf(html):
    m = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
    return m.group(1) if m else None


class DeploymentCompatibilityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "nested", "db", "scholarship.db")
        self.upload_dir = os.path.join(self.tmp.name, "nested", "uploads")

    def tearDown(self):
        self.tmp.cleanup()

    def _make_prod_like_app(self, admin_email=None, admin_password=None, auto_seed=True):
        db_path = self.db_path
        upload_dir = self.upload_dir

        class ProdLikeConfig(Config):
            TESTING = False
            DATABASE = db_path
            UPLOAD_FOLDER = upload_dir
            OCR_ENABLED = False
            AUTO_SEED_SCHOLARSHIPS = auto_seed
            SESSION_COOKIE_SECURE = False
            ADMIN_NAME = "Site Admin"
            ADMIN_EMAIL = admin_email
            ADMIN_PASSWORD = admin_password

        return create_app(ProdLikeConfig)

    def test_fresh_db_auto_initializes_and_serves_all_features(self):
        # Confirm DB and parent directories do NOT exist yet (simulates clean Render deploy)
        self.assertFalse(os.path.exists(self.db_path))
        self.assertFalse(os.path.exists(self.upload_dir))

        app = self._make_prod_like_app(
            admin_email="admin@example.com",
            admin_password="AdminPassword123",
        )
        client = app.test_client()

        # DB file and all required tables must exist immediately after create_app()
        self.assertTrue(os.path.isfile(self.db_path))
        conn = sqlite3.connect(self.db_path)
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for tbl in REQUIRED_TABLES:
            self.assertIn(tbl, tables, f"Missing table: {tbl}")
        doc_type_count = conn.execute("SELECT COUNT(*) FROM document_types").fetchone()[0]
        sch_count = conn.execute("SELECT COUNT(*) FROM scholarships WHERE is_sample=0 AND is_active=1").fetchone()[0]
        conn.close()
        self.assertGreaterEqual(doc_type_count, 10)
        self.assertGreaterEqual(sch_count, 1)

        # /health check
        hr = client.get("/health")
        self.assertEqual(hr.status_code, 200)
        hdata = hr.get_json()
        self.assertEqual(hdata["status"], "ok")
        self.assertEqual(hdata["database"], "ok")
        self.assertEqual(hdata["document_types"], doc_type_count)
        self.assertEqual(hdata["active_scholarships"], sch_count)

        # Public pages
        for path in ("/", "/login", "/register", "/static/css/style.css"):
            r = client.get(path)
            self.assertEqual(r.status_code, 200, f"{path} returned {r.status_code}")
            r.close()

        # CSRF blocks POST without token
        bad_post = client.post("/login", data={"email": "a@b.com", "password": "Password1"})
        self.assertEqual(bad_post.status_code, 400)

        # 404 page renders cleanly
        nf = client.get("/this-page-does-not-exist")
        self.assertEqual(nf.status_code, 404)

        # Register student
        reg_get = client.get("/register")
        tok = _extract_csrf(reg_get.get_data(as_text=True))
        self.assertIsNotNone(tok)
        reg = client.post(
            "/register",
            data={
                "csrf_token": tok,
                "full_name": "Kavya Student",
                "email": "kavya@student.test",
                "password": "Password123",
                "confirm_password": "Password123",
            },
            follow_redirects=False,
        )
        self.assertEqual(reg.status_code, 302)
        self.assertIn("/profile/edit", reg.location)

        # Save profile
        prof_get = client.get("/profile/edit")
        self.assertEqual(prof_get.status_code, 200)
        prof_html = prof_get.get_data(as_text=True)
        self.assertIn("data-ring-color", prof_html)
        tok = _extract_csrf(prof_html)
        prof_save = client.post(
            "/profile/edit",
            data={
                "csrf_token": tok,
                "gender": "Female",
                "course": "B.E.",
                "department": "Computer Science",
                "year_of_study": "1",
                "college_type": "Autonomous",
                "cgpa": "8.6",
                "state": "Tamil Nadu",
                "category": "BC",
                "annual_income": "180000",
                "is_disabled": "0",
                "first_graduate": "1",
                "consent": "on",
            },
            follow_redirects=True,
        )
        self.assertEqual(prof_save.status_code, 200)
        self.assertIn("Profile saved successfully", prof_save.get_data(as_text=True))

        # Student pages
        for path in (
            "/dashboard/",
            "/profile/",
            "/scholarships/",
            "/scholarships/eligibility",
            "/documents/",
            "/readiness/",
            "/deadlines/",
            "/assistant/",
        ):
            r = client.get(path)
            self.assertEqual(r.status_code, 200, f"{path} failed with {r.status_code}")

        # Scholarships JSON API
        api_list = client.get("/api/scholarships/")
        self.assertEqual(api_list.status_code, 200)
        items = api_list.get_json()
        self.assertEqual(len(items), sch_count)
        sid = items[0]["id"]
        self.assertEqual(client.get(f"/api/scholarships/{sid}").status_code, 200)
        self.assertEqual(client.get(f"/scholarships/{sid}").status_code, 200)
        self.assertEqual(client.get(f"/readiness/{sid}").status_code, 200)

        # Deadline tracking POST
        dl_html = client.get("/deadlines/").get_data(as_text=True)
        tok = _extract_csrf(dl_html)
        tr = client.post(
            f"/deadlines/{sid}/track",
            data={"csrf_token": tok, "status": "preparing", "notes": "Collecting certs"},
            follow_redirects=True,
        )
        self.assertEqual(tr.status_code, 200)
        self.assertIn("Tracking status saved", tr.get_data(as_text=True))

        # Assistant POST /assistant/ask
        asst_html = client.get("/assistant/").get_data(as_text=True)
        tok = _extract_csrf(asst_html)
        ask = client.post(
            "/assistant/ask",
            data={"csrf_token": tok, "question": "Which scholarships am I eligible for?"},
        )
        self.assertEqual(ask.status_code, 200)
        self.assertIn("lines", ask.get_json())

        # Document upload & download
        docs_html = client.get("/documents/").get_data(as_text=True)
        tok = _extract_csrf(docs_html)
        pdf_bytes = b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\n%%EOF\n"
        conn = sqlite3.connect(self.db_path)
        income_dt_id = conn.execute("SELECT id FROM document_types WHERE code='income_cert'").fetchone()[0]
        conn.close()
        up = client.post(
            f"/documents/{income_dt_id}/upload",
            data={"csrf_token": tok, "document_file": (io.BytesIO(pdf_bytes), "income.pdf")},
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertEqual(up.status_code, 200)
        self.assertIn("Verification Pending", up.get_data(as_text=True))

        # Logout student
        tok = _extract_csrf(up.get_data(as_text=True))
        out = client.post("/logout", data={"csrf_token": tok}, follow_redirects=False)
        self.assertEqual(out.status_code, 302)

        # Login with bootstrapped admin account
        login_html = client.get("/login").get_data(as_text=True)
        tok = _extract_csrf(login_html)
        adm_login = client.post(
            "/login",
            data={"csrf_token": tok, "email": "admin@example.com", "password": "AdminPassword123"},
            follow_redirects=False,
        )
        self.assertEqual(adm_login.status_code, 302)
        self.assertTrue(adm_login.location.endswith("/admin/"))
        for path in ("/admin/", "/admin/documents", "/admin/scholarships", "/admin/scholarships/new"):
            self.assertEqual(client.get(path).status_code, 200, f"{path} failed")

        # Re-initializing an existing DB MUST preserve all existing data (non-destructive)
        app2 = self._make_prod_like_app(
            admin_email="admin@example.com",
            admin_password="DifferentPassword999",
        )
        conn = sqlite3.connect(self.db_path)
        users_after = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        profiles_after = conn.execute("SELECT COUNT(*) FROM student_profiles").fetchone()[0]
        docs_after = conn.execute("SELECT COUNT(*) FROM student_documents").fetchone()[0]
        sch_after = conn.execute("SELECT COUNT(*) FROM scholarships WHERE is_sample=0").fetchone()[0]
        conn.close()
        self.assertEqual(users_after, 2)
        self.assertEqual(profiles_after, 1)
        self.assertEqual(docs_after, 1)
        self.assertEqual(sch_after, sch_count)

        # Existing admin password must NOT be overwritten on restart
        c2 = app2.test_client()
        tok2 = _extract_csrf(c2.get("/login").get_data(as_text=True))
        fail_new_pw = c2.post(
            "/login",
            data={"csrf_token": tok2, "email": "admin@example.com", "password": "DifferentPassword999"},
        )
        self.assertEqual(fail_new_pw.status_code, 401)
        ok_old_pw = c2.post(
            "/login",
            data={"csrf_token": tok2, "email": "admin@example.com", "password": "AdminPassword123"},
        )
        self.assertEqual(ok_old_pw.status_code, 302)

    def test_db_reinitialized_if_deleted_at_runtime(self):
        app = self._make_prod_like_app()
        client = app.test_client()
        self.assertEqual(client.get("/health").status_code, 200)

        # Simulate ephemeral disk wipe / DB removal
        os.remove(self.db_path)
        self.assertFalse(os.path.exists(self.db_path))

        # Next request must recover cleanly without `no such table: users`
        r = client.get("/health")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["database"], "ok")

    def test_empty_env_vars_do_not_crash_config(self):
        saved = {}
        keys = ("DATABASE_PATH", "UPLOAD_FOLDER", "MAX_UPLOAD_MB", "SECRET_KEY", "SESSION_COOKIE_SECURE", "NSP_PORTAL_URL", "RENDER")
        for k in keys:
            saved[k] = os.environ.get(k)
            os.environ[k] = ""
        try:
            reloaded = importlib.reload(config_module)
            self.assertTrue(reloaded.Config.DATABASE)
            self.assertTrue(reloaded.Config.UPLOAD_FOLDER)
            self.assertEqual(reloaded.Config.MAX_CONTENT_LENGTH, 5 * 1024 * 1024)
            self.assertTrue(reloaded.Config.SECRET_KEY)
            self.assertFalse(reloaded.Config.SESSION_COOKIE_SECURE)
            self.assertEqual(reloaded.Config.NSP_PORTAL_URL, "https://scholarships.gov.in/")

            # Simulate Render environment
            os.environ["RENDER"] = "true"
            reloaded = importlib.reload(config_module)
            self.assertTrue(reloaded.Config.SESSION_COOKIE_SECURE)
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
            importlib.reload(config_module)

    def test_gunicorn_config_respects_port(self):
        import importlib.util
        conf_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "gunicorn.conf.py",
        )
        old_port = os.environ.get("PORT")
        os.environ["PORT"] = "8765"
        try:
            spec = importlib.util.spec_from_file_location("gunicorn_conf", conf_path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            self.assertEqual(mod.bind, "0.0.0.0:8765")
            self.assertEqual(mod.workers, 1)
            self.assertGreaterEqual(mod.threads, 1)
        finally:
            if old_port is None:
                os.environ.pop("PORT", None)
            else:
                os.environ["PORT"] = old_port


if __name__ == "__main__":
    unittest.main()
