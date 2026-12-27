"""
tests/test_admin_verification.py - End-to-end test for the existing Admin Login,
Admin Dashboard, and Document Verification workflow.

Uses an isolated temporary SQLite database and uploads folder; never modifies
real student data or existing uploaded documents.
Run: python -m unittest tests.test_admin_verification -v
"""
import io
import os
import re
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app
from config import Config
from init_db import build_database
from models import document_model, user_model


class AdminVerificationWorkflowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "admin_wf.db")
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
            self.student_id = user_model.create_user(
                "Asha Student", "asha@test.local", "Pass@1234", is_admin=0
            )
            self.other_id = user_model.create_user(
                "Other Student", "other@test.local", "Pass@1234", is_admin=0
            )
            self.admin_id = user_model.create_user(
                "Portal Admin", "admin@test.local", "Admin@1234", is_admin=1
            )
            dts = {d["code"]: d["id"] for d in document_model.get_all_document_types()}
            self.income_id = dts["income_cert"]
            self.bonafide_id = dts["bonafide"]
            # Legacy self-marked document so breakdown verifies all 5 buckets
            document_model.set_document_status(self.student_id, self.bonafide_id, "available")

    def tearDown(self):
        self.tmp.cleanup()

    def _get_csrf(self):
        with self.client.session_transaction() as sess:
            tok = sess.get("_csrf_token")
            if not tok:
                tok = "test-csrf-token"
                sess["_csrf_token"] = tok
            return tok

    def _login(self, email, password):
        tok = self._get_csrf()
        return self.client.post(
            "/login",
            data={"csrf_token": tok, "email": email, "password": password},
            follow_redirects=False,
        )

    def _logout(self):
        tok = self._get_csrf()
        return self.client.post("/logout", data={"csrf_token": tok}, follow_redirects=False)

    def test_full_admin_verification_workflow(self):
        # 1. Logged-out admin routes redirect to /login?next=...
        r = self.client.get("/admin/documents")
        self.assertEqual(r.status_code, 302)
        self.assertIn("/login?next=/admin/documents", r.location)

        # 2. Student logs in -> goes to student dashboard
        r = self._login("asha@test.local", "Pass@1234")
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r.location.endswith("/dashboard/"))

        # 3. Student uploads a valid PDF for Income Certificate
        pdf_v1 = b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\n%%EOF\n"
        tok = self._get_csrf()
        r = self.client.post(
            f"/documents/{self.income_id}/upload",
            data={
                "csrf_token": tok,
                "document_file": (io.BytesIO(pdf_v1), "income_v1.pdf"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertEqual(r.status_code, 200)
        self.assertIn("Verification Pending", r.get_data(as_text=True))

        with self.app.app_context():
            doc_row = document_model.get_student_document(self.student_id, self.income_id)
            self.assertIsNotNone(doc_row)
            self.assertEqual(doc_row["status"], "pending")
            doc_row_id = doc_row["id"]

        # 4. Student CANNOT approve their own document
        tok = self._get_csrf()
        r = self.client.post(
            f"/admin/documents/{doc_row_id}/review",
            data={"csrf_token": tok, "decision": "verified"},
            follow_redirects=False,
        )
        self.assertEqual(r.status_code, 302)
        with self.app.app_context():
            self.assertEqual(
                document_model.get_document_by_id(doc_row_id)["status"], "pending"
            )

        # 5. Student CANNOT overwrite uploaded doc status via legacy toggle
        r = self.client.post(
            f"/documents/{self.income_id}/status",
            data={"csrf_token": tok, "status": "available"},
            follow_redirects=False,
        )
        self.assertEqual(r.status_code, 302)
        with self.app.app_context():
            self.assertEqual(
                document_model.get_document_by_id(doc_row_id)["status"], "pending"
            )

        # 6. Verify another student CANNOT view/download Asha's document
        self._logout()
        self._login("other@test.local", "Pass@1234")
        self.assertEqual(self.client.get(f"/documents/file/{doc_row_id}").status_code, 404)

        # 7. Admin logs in via EXISTING /login -> redirected to /admin/
        self._logout()
        r = self._login("admin@test.local", "Admin@1234")
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r.location.endswith("/admin/"))

        # 8. Admin opens dashboard and document queue -> sees student info, date, Approve & Reject
        adm_dash = self.client.get("/admin/").get_data(as_text=True)
        self.assertIn("View all uploaded (1)", adm_dash)

        queue_html = self.client.get("/admin/documents?status=all").get_data(as_text=True)
        self.assertIn("Asha Student", queue_html)
        self.assertIn("asha@test.local", queue_html)
        self.assertIn("Income Certificate", queue_html)
        self.assertIn("income_v1.pdf", queue_html)
        self.assertIn("Approve (Verify)", queue_html)
        self.assertIn("Reject", queue_html)
        self.assertIn(f"/documents/file/{doc_row_id}", queue_html)

        # 9. Admin views and downloads uploaded file
        view_r = self.client.get(f"/documents/file/{doc_row_id}")
        self.assertEqual(view_r.status_code, 200)
        self.assertEqual(view_r.data, pdf_v1)
        dl_r = self.client.get(f"/documents/file/{doc_row_id}?download=1")
        self.assertEqual(dl_r.status_code, 200)
        self.assertIn("attachment", dl_r.headers.get("Content-Disposition", "").lower())

        # 10. Admin rejection without reason must fail
        tok = self._get_csrf()
        r = self.client.post(
            f"/admin/documents/{doc_row_id}/review",
            data={"csrf_token": tok, "decision": "rejected", "rejection_reason": "   "},
            follow_redirects=True,
        )
        self.assertEqual(r.status_code, 200)
        with self.app.app_context():
            self.assertEqual(document_model.get_document_by_id(doc_row_id)["status"], "pending")

        # 11. Admin rejects WITH reason -> status becomes rejected in SQLite
        reason_text = "Blurry scan, please re-upload clearly"
        r = self.client.post(
            f"/admin/documents/{doc_row_id}/review",
            data={
                "csrf_token": tok,
                "decision": "rejected",
                "rejection_reason": reason_text,
                "return_status": "pending",
            },
            follow_redirects=True,
        )
        self.assertEqual(r.status_code, 200)
        with self.app.app_context():
            row = document_model.get_document_by_id(doc_row_id)
            self.assertEqual(row["status"], "rejected")
            self.assertEqual(row["rejection_reason"], reason_text)

        # 12. Student dashboard immediately shows Rejected status, reason, and all 5 breakdown counts
        self._logout()
        self._login("asha@test.local", "Pass@1234")
        dash_html = self.client.get("/dashboard/").get_data(as_text=True)
        self.assertIn("Verified: 0", dash_html)
        self.assertIn("Verification Pending: 0", dash_html)
        self.assertIn("Rejected: 1", dash_html)
        self.assertIn("Self-marked: 1", dash_html)
        self.assertIn("Missing: 8", dash_html)
        self.assertIn(reason_text, dash_html)
        self.assertIn("Re-upload", dash_html)

        # 13. Student re-uploads rejected document -> resets to pending, clears reason
        pdf_v2 = b"%PDF-1.4\n1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n%%EOF\n"
        tok = self._get_csrf()
        r = self.client.post(
            f"/documents/{self.income_id}/upload",
            data={
                "csrf_token": tok,
                "document_file": (io.BytesIO(pdf_v2), "income_v2_clear.pdf"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertEqual(r.status_code, 200)
        with self.app.app_context():
            row = document_model.get_document_by_id(doc_row_id)
            self.assertEqual(row["status"], "pending")
            self.assertIsNone(row["rejection_reason"])
            self.assertEqual(row["original_filename"], "income_v2_clear.pdf")

        # 14. Admin approves -> status becomes VERIFIED
        self._logout()
        self._login("admin@test.local", "Admin@1234")
        tok = self._get_csrf()
        r = self.client.post(
            f"/admin/documents/{doc_row_id}/review",
            data={
                "csrf_token": tok,
                "decision": "verified",
                "return_status": "pending",
            },
            follow_redirects=True,
        )
        self.assertEqual(r.status_code, 200)
        with self.app.app_context():
            row = document_model.get_document_by_id(doc_row_id)
            self.assertEqual(row["status"], "verified")
            self.assertEqual(row["verification_source"], "admin")
            self.assertEqual(row["reviewed_by"], self.admin_id)
            self.assertIsNotNone(row["reviewed_at"])

        # 15. Student dashboard immediately reflects Verified count in all 5 buckets
        self._logout()
        self._login("asha@test.local", "Pass@1234")
        dash_html = self.client.get("/dashboard/").get_data(as_text=True)
        self.assertIn("Verified: 1", dash_html)
        self.assertIn("Verification Pending: 0", dash_html)
        self.assertIn("Rejected: 0", dash_html)
        self.assertIn("Self-marked: 1", dash_html)
        self.assertIn("Missing: 8", dash_html)

        docs_html = self.client.get("/documents/").get_data(as_text=True)
        self.assertIn("Manual verification by administrator", docs_html)


if __name__ == "__main__":
    unittest.main()
