"""routes/scholarship_routes.py - read-only scholarship data endpoints.
Phase 2 exposes JSON so the seeded database can be verified; Phase 3 adds pages,
Phase 4 adds eligibility and recommendations on top of the same data."""
from flask import Blueprint, jsonify, abort
from models import scholarship_model as sm
from utils.decorators import login_required
from utils.helpers import days_until

scholarship_bp = Blueprint("scholarships", __name__, url_prefix="/api/scholarships")


@scholarship_bp.route("/")
@login_required
def list_scholarships():
    return jsonify([
        {"id": s["id"], "name": s["name"], "provider": s["provider"], "amount": s["amount"],
         "opens_on": s["opens_on"], "closes_on": s["closes_on"],
         "days_left": days_until(s["closes_on"]),
         "is_sample": bool(s["is_sample"]), "is_verified": bool(s["is_verified"])}
        for s in sm.get_all_scholarships()
    ])


@scholarship_bp.route("/<int:scholarship_id>")
@login_required
def scholarship_detail(scholarship_id):
    s = sm.get_scholarship(scholarship_id)
    if s is None:
        abort(404)
    return jsonify({
        "id": s["id"], "name": s["name"], "provider": s["provider"],
        "description": s["description"], "amount": s["amount"],
        "opens_on": s["opens_on"], "closes_on": s["closes_on"],
        "is_sample": bool(s["is_sample"]),
        "criteria": [{"field": c["field"], "operator": c["operator"], "value": c["value"],
                      "mandatory": bool(c["is_mandatory"]), "description": c["description"]}
                     for c in sm.get_criteria(scholarship_id)],
        "documents": [{"name": d["name"], "mandatory": bool(d["is_mandatory"])}
                      for d in sm.get_required_documents(scholarship_id)],
    })
