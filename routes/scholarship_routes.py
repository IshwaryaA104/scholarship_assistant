"""routes/scholarship_routes.py - read-only JSON API for verified non-sample scholarships."""
from flask import Blueprint, jsonify, abort
from models import scholarship_model as sm
from utils.decorators import login_required
from utils.helpers import days_until

scholarship_bp = Blueprint("scholarships", __name__, url_prefix="/api/scholarships")


@scholarship_bp.route("/")
@login_required
def list_scholarships():
    return jsonify([
        {
            "id": s["id"],
            "name": s["name"],
            "provider": s["provider"],
            "amount": s["amount"],
            "opens_on": s["opens_on"],
            "closes_on": s["closes_on"],
            "days_left": days_until(s["closes_on"]),
            "official_url": s["official_url"],
            "application_url": s["application_url"],
            "source_url": s["source_url"],
            "last_verified_on": s["last_verified_on"],
            "application_status": s["application_status"],
            "is_verified": bool(s["is_verified"]),
        }
        for s in sm.get_all_scholarships(active_only=True, exclude_sample=True)
    ])


@scholarship_bp.route("/<int:scholarship_id>")
@login_required
def scholarship_detail(scholarship_id):
    s = sm.get_scholarship(scholarship_id, include_sample=False)
    if s is None:
        abort(404)
    return jsonify({
        "id": s["id"],
        "name": s["name"],
        "provider": s["provider"],
        "description": s["description"],
        "amount": s["amount"],
        "opens_on": s["opens_on"],
        "closes_on": s["closes_on"],
        "official_url": s["official_url"],
        "application_url": s["application_url"],
        "source_url": s["source_url"],
        "last_verified_on": s["last_verified_on"],
        "application_status": s["application_status"],
        "eligibility_summary": s["eligibility_summary"],
        "documents_note": s["documents_note"],
        "is_verified": bool(s["is_verified"]),
        "criteria": [
            {
                "field": c["field"],
                "operator": c["operator"],
                "value": c["value"],
                "mandatory": bool(c["is_mandatory"]),
                "description": c["description"],
            }
            for c in sm.get_criteria(scholarship_id)
        ],
        "documents": [
            {"name": d["name"], "mandatory": bool(d["is_mandatory"])}
            for d in sm.get_required_documents(scholarship_id)
        ],
    })
