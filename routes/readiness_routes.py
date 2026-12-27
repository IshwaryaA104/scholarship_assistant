"""routes/readiness_routes.py - Module 6: Readiness Gap Analyzer pages.

/readiness/        readiness overview for every scholarship
/readiness/<id>    full score breakdown and action plan for one scholarship
"""
from flask import Blueprint, render_template, session, abort

from services import readiness_service as rs
from utils.decorators import login_required

readiness_bp = Blueprint("readiness", __name__, url_prefix="/readiness")


@readiness_bp.route("/")
@login_required
def index():
    user_id = session.get("user_id")
    analyses = rs.analyze_all(user_id)
    open_items = [a for a in analyses if not a["is_closed"]]
    average = round(sum(a["score"] for a in open_items) / len(open_items)) if open_items else 0
    return render_template(
        "readiness/readiness.html",
        analyses=analyses,
        average=average,
        ready_count=sum(1 for a in open_items if a["level"] == "Ready"),
        open_count=len(open_items),
    )


@readiness_bp.route("/<int:scholarship_id>")
@login_required
def detail(scholarship_id):
    user_id = session.get("user_id")
    analysis = rs.analyze_scholarship(user_id, scholarship_id)
    if analysis is None:
        abort(404)
    return render_template("readiness/readiness_detail.html", a=analysis)