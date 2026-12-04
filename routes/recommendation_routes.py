"""routes/recommendation_routes.py - Modules 3 & 4 pages:
scholarship recommendations and the eligibility analysis for one scholarship.

The JSON API in scholarship_routes.py (/api/scholarships) is left untouched.
"""
from flask import Blueprint, render_template, session, abort, request

from models import profile_model, scholarship_model as sm
from services import eligibility_service as es
from services import document_service as ds
from utils.decorators import login_required

recommendation_bp = Blueprint("recommendations", __name__, url_prefix="/scholarships")

VALID_FILTERS = ("all", "eligible", "needs_info", "not_eligible")


@recommendation_bp.route("/")
@login_required
def index():
    """Ranked list of scholarships for the logged-in student."""
    user_id = session.get("user_id")
    profile = profile_model.get_profile(user_id)

    status_filter = request.args.get("status", "all")
    if status_filter not in VALID_FILTERS:
        status_filter = "all"

    all_reports = es.recommend_for_user(user_id)          # ranked, all statuses
    counts = es.summarize(all_reports)                     # used for the tab badges

    if status_filter == "all":
        reports = all_reports
    else:
        reports = [r for r in all_reports if r["status"] == status_filter]

    return render_template(
        "scholarships/recommendations.html",
        reports=reports,
        counts=counts,
        status_filter=status_filter,
        has_profile=bool(profile),
        disclaimer=es.DISCLAIMER,
    )


@recommendation_bp.route("/<int:scholarship_id>")
@login_required
def detail(scholarship_id):
    """Explainable eligibility analysis for one scholarship."""
    user_id = session.get("user_id")
    report = es.report_for_user(user_id, scholarship_id)
    if report is None:
        abort(404)

    documents = sm.get_required_documents(scholarship_id) or []
    doc_report = ds.scholarship_document_report(user_id, scholarship_id)
    profile = profile_model.get_profile(user_id)

    return render_template(
        "scholarships/eligibility.html",
        report=report,
        documents=documents,
        doc_report=doc_report,
        has_profile=bool(profile),
        disclaimer=es.DISCLAIMER,
    )