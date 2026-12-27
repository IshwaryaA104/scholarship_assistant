"""routes/recommendation_routes.py - Modules 3 & 4 pages:
scholarship recommendations, eligibility listing, and per-scholarship analysis.

Always reads live non-sample records from SQLite and matches them against
the logged-in student's profile.
"""
from flask import Blueprint, render_template, session, abort, request

from models import profile_model, scholarship_model as sm
from services import eligibility_service as es
from services import document_service as ds
from utils.decorators import login_required

recommendation_bp = Blueprint("recommendations", __name__, url_prefix="/scholarships")

VALID_FILTERS = ("all", "eligible", "needs_info", "not_eligible")


def _render_listing(status_filter):
    user_id = session.get("user_id")
    profile_row = profile_model.get_profile(user_id)
    profile = dict(profile_row) if profile_row else {}
    completeness, _ = profile_model.profile_completeness(profile_row)

    if status_filter not in VALID_FILTERS:
        status_filter = "all"

    all_reports = es.recommend_for_user(user_id)          # ranked, live DB query
    counts = es.summarize(all_reports)                     # used for the tab badges
    hidden_sample_count = sm.count_hidden_sample()

    if status_filter == "all":
        reports = all_reports
    else:
        reports = [r for r in all_reports if r["status"] == status_filter]

    # Attach live required documents & verification status for every displayed card
    for r in reports:
        r["doc_report"] = ds.scholarship_document_report(user_id, r["scholarship"]["id"])

    return render_template(
        "scholarships/recommendations.html",
        reports=reports,
        counts=counts,
        status_filter=status_filter,
        has_profile=bool(profile_row),
        profile=profile,
        completeness=round(completeness),
        hidden_sample_count=hidden_sample_count,
        disclaimer=es.DISCLAIMER,
    )


@recommendation_bp.route("/")
@login_required
def index():
    """Ranked list of scholarships for the logged-in student."""
    return _render_listing(request.args.get("status", "all"))


@recommendation_bp.route("/eligibility")
@login_required
def eligibility():
    """Dedicated Eligibility route showing eligible scholarships and reasons."""
    return _render_listing("eligible")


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
