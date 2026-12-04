"""routes/dashboard_routes.py - landing page and the student dashboard.
The dashboard combines data from the profile, scholarship, notification,
tracking, readiness, deadline and document services."""
from flask import Blueprint, render_template, session
from models import profile_model, scholarship_model, notification_model, tracking_model
from services import readiness_service as rs
from services import deadline_service as dl
from services import document_service as ds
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

    # Create reminders for tracked scholarships closing within 7 days,
    # before the notifications are read below.
    dl.sync_notifications(uid)

    deadline_items = dl.build_deadlines(uid)
    docs = ds.list_documents(uid)
    missing_docs = sorted((d for d in docs if d["status"] == "missing"),
                          key=lambda d: -d["needed_by"])[:4]

    return render_template(
        "dashboard/dashboard.html",
        profile=profile, completeness=percent,
        total_scholarships=scholarship_model.count_scholarships(),
        notifications=notification_model.get_unread(uid),
        tracking_counts=tracking_model.status_counts(uid),
        # new in this step
        readiness=rs.overview(uid),
        upcoming=dl.upcoming(uid, 3),
        deadline_summary=dl.summary(deadline_items),
        doc_summary=ds.summary(uid),
        missing_docs=missing_docs,
    )