"""routes/deadline_routes.py - Module 7: Deadline Tracker pages.

/deadlines/                  deadlines sorted by urgency, with tracking status
/deadlines/<id>/track (POST) save tracking status and notes for one scholarship
"""
from flask import Blueprint, render_template, request, redirect, url_for, session, flash

from services import deadline_service as dl
from utils.decorators import login_required

deadline_bp = Blueprint("deadlines", __name__, url_prefix="/deadlines")


@deadline_bp.route("/")
@login_required
def index():
    user_id = session.get("user_id")
    dl.sync_notifications(user_id)          # reminders for tracked, urgent scholarships
    items = dl.build_deadlines(user_id)
    return render_template(
        "deadlines/deadlines.html",
        items=items,
        summary=dl.summary(items),
        status_labels=dl.STATUS_LABELS,
    )


@deadline_bp.route("/<int:scholarship_id>/track", methods=["POST"])
@login_required
def track(scholarship_id):
    user_id = session.get("user_id")
    status = request.form.get("status", "")
    notes = request.form.get("notes")

    if dl.set_tracking(user_id, scholarship_id, status, notes):
        flash("Tracking status saved.", "success")
    else:
        flash("Could not save that status. Please try again.", "danger")

    return redirect(url_for("deadlines.index"))