"""
tests/test_phase2.py - Tests for Phase 2: database, auth, profile, scholarship data.
Run from project root:  python -m unittest discover -s tests -v
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app
from config import Config
from init_db import build_database


class BaseCase(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        build_database(self.path)

        class Cfg(Config):
            TESTING = True
            DATABASE = self.path
        self.app = create_app(Cfg)
        self.app.config["CSRF_ENABLED"] = False
        self.client = self.app.test_client()

    def tearDown(self):
        os.remove(self.path)

    def login(self, email="priya@demo.test", password="Demo@1234"):
        return self.client.post("/login", data={"email": email, "password": password})

    def valid_profile(self, **over):
        data = {"gender": "Female", "course": "B.E.", "department": "CSE (AI&ML)", "year_of_study": "2",
                "college_type": "Private", "cgpa": "8.1", "state": "Tamil Nadu", "annual_income": "200000",
                "category": "BC", "is_disabled": "0", "first_graduate": "1", "consent": "on"}
        data.update(over)
        return data


class TestDatabase(BaseCase):
    def test_tables_and_seed_data(self):
        import sqlite3
        conn = sqlite3.connect(self.path)
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for t in ("users", "student_profiles", "scholarships", "eligibility_criteria", "student_documents",
                  "scholarship_recommendations", "application_tracking", "notifications",
                  "document_types", "scholarship_documents"):
            self.assertIn(t, tables)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM scholarships").fetchone()[0], 10)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM scholarships WHERE is_sample=1").fetchone()[0], 10)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM scholarships WHERE is_verified=1").fetchone()[0], 0)
        conn.close()

    def test_passwords_are_hashed(self):
        import sqlite3
        conn = sqlite3.connect(self.path)
        h = conn.execute("SELECT password_hash FROM users WHERE email='priya@demo.test'").fetchone()[0]
        self.assertNotIn("Demo@1234", h)
        conn.close()


class TestAuth(BaseCase):
    def test_register_success_redirects_to_profile(self):
        r = self.client.post("/register", data={"full_name": "New Student", "email": "new@test.com",
                                                "password": "Strong123", "confirm_password": "Strong123"})
        self.assertEqual(r.status_code, 302)
        self.assertIn("/profile/edit", r.location)

    def test_register_weak_password_rejected(self):
        r = self.client.post("/register", data={"full_name": "X Y", "email": "x@test.com",
                                                "password": "short", "confirm_password": "short"})
        self.assertEqual(r.status_code, 400)

    def test_register_duplicate_email_rejected(self):
        r = self.client.post("/register", data={"full_name": "Dup", "email": "PRIYA@demo.test",
                                                "password": "Strong123", "confirm_password": "Strong123"})
        self.assertEqual(r.status_code, 400)

    def test_login_success_and_logout(self):
        self.assertEqual(self.login().status_code, 302)
        self.assertEqual(self.client.get("/dashboard/").status_code, 200)
        self.client.post("/logout")
        self.assertEqual(self.client.get("/dashboard/").status_code, 302)

    def test_login_wrong_password(self):
        self.assertEqual(self.login(password="Wrong123").status_code, 401)

    def test_protected_page_redirects_when_logged_out(self):
        r = self.client.get("/profile/")
        self.assertEqual(r.status_code, 302)
        self.assertIn("/login", r.location)

    def test_open_redirect_blocked(self):
        r = self.client.post("/login?next=https://evil.com", data={"email": "priya@demo.test", "password": "Demo@1234"})
        self.assertNotIn("evil.com", r.location)

    def test_csrf_blocks_post_without_token(self):
        self.app.config["CSRF_ENABLED"] = True
        r = self.client.post("/login", data={"email": "priya@demo.test", "password": "Demo@1234"})
        self.assertEqual(r.status_code, 400)

    def test_delete_account_removes_data(self):
        self.login()
        self.client.post("/account/delete")
        self.assertEqual(self.login().status_code, 401)
        import sqlite3
        conn = sqlite3.connect(self.path)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM student_profiles WHERE user_id=1").fetchone()[0], 0)
        conn.close()


class TestProfile(BaseCase):
    def test_view_and_edit_pages_load(self):
        self.login()
        self.assertEqual(self.client.get("/profile/").status_code, 200)
        self.assertEqual(self.client.get("/profile/edit").status_code, 200)

    def test_save_valid_profile(self):
        self.login("arjun@demo.test")
        r = self.client.post("/profile/edit", data=self.valid_profile(cgpa="7.5"))
        self.assertEqual(r.status_code, 302)
        page = self.client.get("/profile/").get_data(as_text=True)
        self.assertIn("7.5", page)

    def test_invalid_cgpa_rejected(self):
        self.login()
        self.assertEqual(self.client.post("/profile/edit", data=self.valid_profile(cgpa="11")).status_code, 400)

    def test_consent_required(self):
        self.login()
        d = self.valid_profile()
        d.pop("consent")
        self.assertEqual(self.client.post("/profile/edit", data=d).status_code, 400)

    def test_optional_sensitive_fields_can_be_blank(self):
        self.login()
        r = self.client.post("/profile/edit", data=self.valid_profile(annual_income="", category=""))
        self.assertEqual(r.status_code, 302)

    def test_completeness_function(self):
        from models.profile_model import profile_completeness
        pct, missing = profile_completeness(None)
        self.assertEqual(pct, 0.0)
        full = {f: 1 for f in ["course", "department", "year_of_study", "college_type", "cgpa", "state",
                               "gender", "annual_income", "category", "is_disabled", "first_graduate"]}
        self.assertEqual(profile_completeness(full)[0], 100.0)


class TestScholarshipApi(BaseCase):
    def test_list_requires_login(self):
        self.assertEqual(self.client.get("/api/scholarships/").status_code, 302)

    def test_list_and_detail(self):
        self.login()
        data = self.client.get("/api/scholarships/").get_json()
        self.assertEqual(len(data), 10)
        self.assertTrue(all(s["is_sample"] for s in data))
        detail = self.client.get("/api/scholarships/1").get_json()
        self.assertTrue(detail["criteria"])
        self.assertTrue(detail["documents"])
        self.assertEqual(self.client.get("/api/scholarships/999").status_code, 404)


if __name__ == "__main__":
    unittest.main()
