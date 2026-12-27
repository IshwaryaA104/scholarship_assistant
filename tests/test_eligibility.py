"""
tests/test_eligibility.py - Tests for eligibility calculation, live DB fetching,
profile matching, inline reasons display, and sample-data exclusion.

Uses an isolated temporary SQLite database; never writes dummy data to the live DB.
Run: python -m unittest tests.test_eligibility -v
"""
import os
import sys
import tempfile
import unittest
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app
from config import Config
from init_db import build_database
from models import user_model, profile_model, scholarship_model
from services import eligibility_service as es


class EligibilityTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "elig_test.db")
        self.upload_dir = os.path.join(self.tmp.name, "uploads")
        os.makedirs(self.upload_dir, exist_ok=True)
        build_database(self.db_path)

        db_path = self.db_path
        upload_dir = self.upload_dir

        class TestCfg(Config):
            TESTING = True
            DATABASE = db_path
            UPLOAD_FOLDER = upload_dir
            OCR_ENABLED = False

        self.app = create_app(TestCfg)
        self.client = self.app.test_client()

        with self.app.app_context():
            self.uid_match = user_model.create_user("Priya Match", "priya@test.local", "Pass@1234")
            self.uid_miss = user_model.create_user("Arjun Miss", "arjun@test.local", "Pass@1234")
            self.uid_zero_inc = user_model.create_user("Zero Income", "zero@test.local", "Pass@1234")

            profile_model.save_profile(self.uid_match, {
                "gender": "Female", "course": "B.E.", "department": "AIML",
                "year_of_study": 2, "college_type": "Autonomous", "cgpa": 8.2,
                "annual_income": 100000, "category": "SC", "state": "Tamil Nadu",
                "is_disabled": 0, "first_graduate": 1, "consent_given": 1,
            })
            profile_model.save_profile(self.uid_miss, {
                "gender": "Male", "course": "B.A.", "department": "History",
                "year_of_study": 1, "college_type": "Private", "cgpa": 5.0,
                "annual_income": 900000, "category": None, "state": "Delhi",
                "is_disabled": 0, "first_graduate": 0, "consent_given": 1,
            })
            profile_model.save_profile(self.uid_zero_inc, {
                "gender": "Female", "course": "B.E.", "department": "CSE",
                "year_of_study": 2, "college_type": "Government", "cgpa": 9.0,
                "annual_income": 0, "category": None, "state": "Tamil Nadu",
                "is_disabled": 0, "first_graduate": 1, "consent_given": 1,
            })

    def tearDown(self):
        self.tmp.cleanup()

    def _login(self, uid, name="Student", is_admin=False):
        with self.client.session_transaction() as sess:
            sess["user_id"] = uid
            sess["user_name"] = name
            sess["is_admin"] = is_admin
            sess["_csrf_token"] = "tok"

    def test_empty_db_with_hidden_sample_records(self):
        with self.app.app_context():
            scholarship_model.add_scholarship({
                "name": "SAMPLE - Hidden Dummy",
                "provider": "Dummy",
                "is_sample": 1,
                "is_active": 0,
            })
            self.assertEqual(es.recommend_for_user(self.uid_match), [])

        self._login(self.uid_match)
        resp = self.client.get("/scholarships/eligibility")
        self.assertEqual(resp.status_code, 200)
        body = resp.get_data(as_text=True)
        self.assertNotIn("Hidden Dummy", body)
        self.assertIn("0 active non-sample scholarship records", body)
        self.assertIn("1 legacy sample record", body)

    def test_matching_scholarships_returned_with_reasons(self):
        in_30 = (date.today() + timedelta(days=30)).isoformat()
        with self.app.app_context():
            # Hidden sample row must be ignored
            scholarship_model.add_scholarship({
                "name": "SAMPLE - Must Ignore",
                "provider": "Fake",
                "is_sample": 1, "is_active": 1, "is_verified": 1,
            })
            # Real matching scheme with slash list, numeric comparisons, boolean, and wildcard
            sid1 = scholarship_model.add_scholarship({
                "name": "Test Engineering Merit Scheme",
                "provider": "Test Ministry",
                "amount": 30000,
                "closes_on": in_30,
                "application_url": "https://scholarships.gov.in/",
                "source_url": "https://scholarships.gov.in/",
                "last_verified_on": date.today().isoformat(),
                "application_status": "open",
                "is_sample": 0, "is_active": 1, "is_verified": 1,
            })
            scholarship_model.add_criterion(sid1, "cgpa", "gte", "7.5", 1, "Minimum CGPA 7.5")
            scholarship_model.add_criterion(sid1, "annual_income", "lte", "250000", 1, "Income up to 2.5L")
            scholarship_model.add_criterion(sid1, "category", "in", "SC/ST/OBC", 1, "SC/ST/OBC eligible")
            scholarship_model.add_criterion(sid1, "course", "in", "B.E., B.Tech", 1, "B.E. or B.Tech")
            scholarship_model.add_criterion(sid1, "first_graduate", "is_true", "", 0, "First grad preferred")

            # Wildcard scheme (open to all categories even if optional category is blank)
            sid2 = scholarship_model.add_scholarship({
                "name": "Test Open To All Scheme",
                "provider": "Test Council",
                "closes_on": in_30,
                "is_sample": 0, "is_active": 1, "is_verified": 1,
            })
            scholarship_model.add_criterion(sid2, "category", "in", "All", 1, "All categories")
            scholarship_model.add_criterion(sid2, "annual_income", "lte", "200000", 1, "Income <= 2L")

            # Scheme with NO structured criteria yet -> must be needs_info (0%), not false-positive eligible
            sid3 = scholarship_model.add_scholarship({
                "name": "Test Draft Without Rules",
                "provider": "Test Dept",
                "is_sample": 0, "is_active": 1, "is_verified": 0,
            })

            # Check calculations
            reports = es.recommend_for_user(self.uid_match)
            summary = es.summarize(reports)
            self.assertEqual(summary["total"], 3)
            self.assertEqual(summary["eligible"], 2)
            self.assertEqual(summary["needs_info"], 1)

            r_draft = es.report_for_user(self.uid_match, sid3)
            self.assertEqual(r_draft["status"], "needs_info")
            self.assertEqual(r_draft["match_score"], 0)

            # Zero income + blank optional category must still match wildcard scheme
            r_zero = es.report_for_user(self.uid_zero_inc, sid2)
            self.assertEqual(r_zero["status"], "eligible")
            self.assertEqual(r_zero["match_score"], 100)

            # Non-matching student
            r_miss = es.report_for_user(self.uid_miss, sid1)
            self.assertEqual(r_miss["status"], "not_eligible")
            self.assertTrue(len(r_miss["failed_reasons"]) >= 1)

        # Verify HTTP Eligibility pages display matching records AND reasons
        self._login(self.uid_match, "Priya Match")
        for url in ("/scholarships/eligibility", "/scholarships/?status=eligible"):
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200)
            html = resp.get_data(as_text=True)
            self.assertIn("Test Engineering Merit Scheme", html)
            self.assertIn("Test Open To All Scheme", html)
            self.assertNotIn("Test Draft Without Rules", html)
            self.assertNotIn("Must Ignore", html)
            self.assertIn("Eligibility criteria", html)
            self.assertIn("Required documents", html)
            self.assertIn("CGPA at least 7.5", html)
            self.assertIn("Apply Now", html)
            self.assertIn("Matching against your profile", html)

        # Verify non-eligible student sees failed reasons on "not_eligible" tab
        self._login(self.uid_miss, "Arjun Miss")
        resp = self.client.get("/scholarships/?status=not_eligible")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("Not met", html)
        self.assertIn("Test Engineering Merit Scheme", html)

    def test_existing_features_unaffected(self):
        self._login(self.uid_match, "Priya Match")
        for path in ("/dashboard/", "/profile/", "/documents/", "/readiness/", "/deadlines/", "/assistant/"):
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 200, f"{path} failed with {resp.status_code}")


if __name__ == "__main__":
    unittest.main()
