"""routes/dashboard_routes.py - landing page and the student dashboard.
Combines profile, verified scholarships, document verification statuses,
Aadhaar workflow status, readiness, deadlines, tracking, and notifications."""
from flask import Blueprint, render_template, session
from models import profile_model, scholarship_model, notification_model, tracking_model, document_model
from services import readiness_service as rs
from services import deadline_service as dl
from services import document_service as ds
from services import verification_service as vs
from utils.decorators import login_required

main_bp = Blueprint("main", __name__)
dashboard_bp = Blueprint("dashboard", __name__, url_prefix="/dashboard")


@main_bp.route("/")
def landing():
    return render_template("landing.html")


@dashboard_bp.route("/")
@login_required
def index():
    uid = session["user_id"]
    profile = profile_model.get_profile(uid)
    percent, missing = profile_model.profile_completeness(profile)

    dl.sync_notifications(uid)

    deadline_items = dl.build_deadlines(uid)
    docs = ds.list_documents(uid)
    # Prioritize rejected, then missing, then unverified self-marked, then pending
    order = {"rejected": 0, "missing": 1, "available": 2, "pending": 3}
    action_docs = sorted(
        (d for d in docs if d["status"] != "verified"),
        key=lambda d: (order.get(d["status"], 9), -d["needed_by"]),
    )[:5]

    admin_pending = 0
    if session.get("is_admin"):
        admin_pending = document_model.admin_document_counts()["pending"]

    return render_template(
        "dashboard/dashboard.html",
        profile=profile,
        completeness=percent,
        total_scholarships=scholarship_model.count_scholarships(verified_only=False),
        verified_scholarships=scholarship_model.count_scholarships(verified_only=True),
        notifications=notification_model.get_unread(uid),
        tracking_counts=tracking_model.status_counts(uid),
        readiness=rs.overview(uid),
        upcoming=dl.upcoming(uid, 3),
        deadline_summary=dl.summary(deadline_items),
        doc_summary=ds.summary(uid),
        missing_docs=action_docs,
        aadhaar=vs.get_student_aadhaar_status(uid),
        admin_pending=admin_pending,
    )
