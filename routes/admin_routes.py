"""routes/admin_routes.py - Administrator console:
  /admin/                                  overview
  /admin/documents                         review uploaded documents (Verified / Rejected + reason)
  /admin/documents/<row_id>/review (POST)  save review decision
  /admin/scholarships                      manage verified official scholarship records (NSP)
  /admin/scholarships/new          (GET/POST) add scholarship record
  /admin/scholarships/<id>/edit    (GET/POST) edit scholarship, criteria, and required documents
  /admin/scholarships/<id>/toggle  (POST)  activate / deactivate
  /admin/scholarships/<id>/delete  (POST)  delete record
  /admin/scholarships/<id>/criteria/add (POST) add eligibility rule
  /admin/scholarships/<id>/criteria/<cid>/delete (POST) remove rule
"""
from datetime import date
from urllib.parse import urlparse

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, session, url_for

from models import document_model, scholarship_model as sm
from services import document_service as ds
from services import ocr_service
from services import verification_service as vs
from utils.decorators import admin_required
from utils.helpers import parse_date

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")

ALLOWED_CRITERIA_FIELDS = (
    "cgpa", "annual_income", "category", "state", "year_of_study",
    "course", "department", "college_type", "gender", "is_disabled", "first_graduate",
)
ALLOWED_OPERATORS = ("eq", "ne", "in", "not_in", "gte", "lte", "gt", "lt", "between", "is_true", "is_false")
PROVIDER_TYPES = ("Government (Central)", "Government (State)", "UGC / AICTE", "Institution", "Private / Trust")


def _clean_https_url(raw, label):
    """Allow only valid https:// (or http:// for rare official portals) URLs, else return error."""
    val = (raw or "").strip()
    if not val:
        return None, None
    parsed = urlparse(val)
    if parsed.scheme not in ("https", "http") or not parsed.netloc or "." not in parsed.netloc:
        return None, f"{label} must be a valid official URL starting with https://"
    return val[:500], None


def _clean_scholarship_form(form, admin_user_id):
    errors = []
    name = (form.get("name") or "").strip()
    provider = (form.get("provider") or "").strip()
    if not name:
        errors.append("Scholarship name is required.")
    if not provider:
        errors.append("Provider / Ministry name is required.")

    amount_raw = (form.get("amount") or "").strip().replace(",", "")
    amount = None
    if amount_raw:
        try:
            amount = int(amount_raw)
            if amount < 0:
                raise ValueError()
        except ValueError:
            errors.append("Amount must be a non-negative whole number (INR).")

    opens_on = (form.get("opens_on") or "").strip() or None
    closes_on = (form.get("closes_on") or "").strip() or None
    if opens_on and parse_date(opens_on) is None:
        errors.append("Opens On date must use YYYY-MM-DD format.")
    if closes_on and parse_date(closes_on) is None:
        errors.append("Closes On date must use YYYY-MM-DD format.")

    official_url, err = _clean_https_url(form.get("official_url"), "Official website URL")
    if err:
        errors.append(err)
    application_url, err = _clean_https_url(form.get("application_url"), "Official application URL")
    if err:
        errors.append(err)
    source_url, err = _clean_https_url(form.get("source_url"), "Source verification URL")
    if err:
        errors.append(err)

    is_verified = 1 if form.get("is_verified") == "on" else 0
    is_active = 1 if form.get("is_active") == "on" else 0

    last_verified_on = (form.get("last_verified_on") or "").strip() or None
    if last_verified_on and parse_date(last_verified_on) is None:
        errors.append("Last Verified On date must use YYYY-MM-DD format.")
    if is_verified and not last_verified_on:
        last_verified_on = date.today().isoformat()

    if is_verified and not (source_url or official_url):
        errors.append("To mark a scholarship as Verified, provide a Source URL or Official Website URL.")

    app_status = (form.get("application_status") or "unknown").strip().lower()
    if app_status not in sm.APPLICATION_STATUSES:
        app_status = "unknown"

    data = {
        "name": name,
        "provider": provider,
        "provider_type": (form.get("provider_type") or "").strip() or None,
        "description": (form.get("description") or "").strip() or None,
        "amount": amount,
        "opens_on": opens_on,
        "closes_on": closes_on,
        "official_url": official_url,
        "application_url": application_url,
        "source_url": source_url,
        "last_verified_on": last_verified_on,
        "verified_by": admin_user_id if is_verified else None,
        "application_status": app_status,
        "eligibility_summary": (form.get("eligibility_summary") or "").strip() or None,
        "documents_note": (form.get("documents_note") or "").strip() or None,
        "source_note": (form.get("source_note") or "").strip() or None,
        "is_verified": is_verified,
        "is_active": is_active,
        "is_sample": 0,
    }
    return data, errors


def _parse_doc_links(form):
    """Read required/optional document checkboxes from the scholarship form."""
    entries = []
    for dt in document_model.get_all_document_types():
        mode = form.get(f"doc_mode_{dt['id']}", "none")
        if mode == "mandatory":
            entries.append((dt["id"], 1))
        elif mode == "optional":
            entries.append((dt["id"], 0))
    return entries


# ---------------------------------------------------------------------------
# Overview
# ---------------------------------------------------------------------------
@admin_bp.route("/")
@admin_required
def dashboard():
    return render_template(
        "admin/dashboard.html",
        sch_counts=sm.admin_counts(),
        doc_counts=document_model.admin_document_counts(),
        nsp_url=current_app.config.get("NSP_PORTAL_URL", "https://scholarships.gov.in/"),
        aadhaar_info=vs.aadhaar_integration_status(),
        issuer_info=vs.issuer_api_status(),
        ocr_info=ocr_service.ocr_status_info(),
    )


# ---------------------------------------------------------------------------
# Document verification queue
# ---------------------------------------------------------------------------
@admin_bp.route("/documents")
@admin_required
def documents():
    status_filter = request.args.get("status", "pending")
    if status_filter not in ("pending", "verified", "rejected", "all"):
        status_filter = "pending"
    return render_template(
        "admin/documents.html",
        items=ds.list_admin_queue(status_filter),
        counts=document_model.admin_document_counts(),
        status_filter=status_filter,
        issuer_info=vs.issuer_api_status(),
        ocr_info=ocr_service.ocr_status_info(),
    )


@admin_bp.route("/documents/<int:doc_row_id>/review", methods=["POST"])
@admin_required
def review_document(doc_row_id):
    decision = (request.form.get("decision") or "").strip().lower()
    reason = request.form.get("rejection_reason", "")
    return_status = (request.form.get("return_status") or "pending").strip().lower()
    if return_status not in ("pending", "verified", "rejected", "all"):
        return_status = "pending"
    ok, msg = ds.admin_review(doc_row_id, decision, session["user_id"], rejection_reason=reason)
    flash(msg, "success" if ok else "danger")
    return redirect(url_for("admin.documents", status=return_status))


# ---------------------------------------------------------------------------
# Scholarship records management (NSP / official verified data)
# ---------------------------------------------------------------------------
@admin_bp.route("/scholarships")
@admin_required
def scholarships():
    return render_template(
        "admin/scholarships.html",
        scholarships=sm.get_admin_scholarships(),
        counts=sm.admin_counts(),
        nsp_url=current_app.config.get("NSP_PORTAL_URL", "https://scholarships.gov.in/"),
    )


@admin_bp.route("/scholarships/new", methods=["GET", "POST"])
@admin_required
def new_scholarship():
    doc_types = document_model.get_all_document_types()
    if request.method == "POST":
        data, errors = _clean_scholarship_form(request.form, session["user_id"])
        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template(
                "admin/scholarship_form.html",
                scholarship=request.form.to_dict(),
                editing=False,
                criteria=[],
                doc_types=doc_types,
                doc_modes={dt["id"]: request.form.get(f"doc_mode_{dt['id']}", "none") for dt in doc_types},
                provider_types=PROVIDER_TYPES,
                app_statuses=sm.APPLICATION_STATUSES,
                fields=ALLOWED_CRITERIA_FIELDS,
                operators=ALLOWED_OPERATORS,
                nsp_url=current_app.config.get("NSP_PORTAL_URL", "https://scholarships.gov.in/"),
            ), 400
        sid = sm.add_scholarship(data)
        sm.replace_required_documents(sid, _parse_doc_links(request.form))
        flash("Scholarship record saved. You can now add structured eligibility rules below.", "success")
        return redirect(url_for("admin.edit_scholarship", scholarship_id=sid))

    return render_template(
        "admin/scholarship_form.html",
        scholarship={"is_active": 1, "application_status": "unknown", "source_url": ""},
        editing=False,
        criteria=[],
        doc_types=doc_types,
        doc_modes={},
        provider_types=PROVIDER_TYPES,
        app_statuses=sm.APPLICATION_STATUSES,
        fields=ALLOWED_CRITERIA_FIELDS,
        operators=ALLOWED_OPERATORS,
        nsp_url=current_app.config.get("NSP_PORTAL_URL", "https://scholarships.gov.in/"),
    )


@admin_bp.route("/scholarships/<int:scholarship_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_scholarship(scholarship_id):
    existing = sm.get_scholarship(scholarship_id, include_sample=True)
    if existing is None:
        abort(404)
    doc_types = document_model.get_all_document_types()

    if request.method == "POST":
        data, errors = _clean_scholarship_form(request.form, session["user_id"])
        if errors:
            for e in errors:
                flash(e, "danger")
            merged = dict(existing)
            merged.update(request.form.to_dict())
            return render_template(
                "admin/scholarship_form.html",
                scholarship=merged,
                editing=True,
                criteria=sm.get_criteria(scholarship_id),
                doc_types=doc_types,
                doc_modes={dt["id"]: request.form.get(f"doc_mode_{dt['id']}", "none") for dt in doc_types},
                provider_types=PROVIDER_TYPES,
                app_statuses=sm.APPLICATION_STATUSES,
                fields=ALLOWED_CRITERIA_FIELDS,
                operators=ALLOWED_OPERATORS,
                nsp_url=current_app.config.get("NSP_PORTAL_URL", "https://scholarships.gov.in/"),
            ), 400
        sm.update_scholarship(scholarship_id, data)
        sm.replace_required_documents(scholarship_id, _parse_doc_links(request.form))
        flash("Scholarship record updated.", "success")
        return redirect(url_for("admin.edit_scholarship", scholarship_id=scholarship_id))

    linked = sm.get_required_documents(scholarship_id)
    doc_modes = {
        r["document_type_id"]: ("mandatory" if r["is_mandatory"] else "optional")
        for r in linked
    }
    return render_template(
        "admin/scholarship_form.html",
        scholarship=dict(existing),
        editing=True,
        criteria=sm.get_criteria(scholarship_id),
        doc_types=doc_types,
        doc_modes=doc_modes,
        provider_types=PROVIDER_TYPES,
        app_statuses=sm.APPLICATION_STATUSES,
        fields=ALLOWED_CRITERIA_FIELDS,
        operators=ALLOWED_OPERATORS,
        nsp_url=current_app.config.get("NSP_PORTAL_URL", "https://scholarships.gov.in/"),
    )


@admin_bp.route("/scholarships/<int:scholarship_id>/criteria/add", methods=["POST"])
@admin_required
def add_criterion(scholarship_id):
    if sm.get_scholarship(scholarship_id, include_sample=True) is None:
        abort(404)
    field = (request.form.get("field") or "").strip()
    operator = (request.form.get("operator") or "").strip()
    value = (request.form.get("value") or "").strip()
    description = (request.form.get("description") or "").strip()
    is_mandatory = 1 if request.form.get("is_mandatory") == "on" else 0

    if field not in ALLOWED_CRITERIA_FIELDS or operator not in ALLOWED_OPERATORS or not description:
        flash("Please select a valid field, operator, and enter a description.", "danger")
    else:
        sm.add_criterion(scholarship_id, field, operator, value or None, is_mandatory, description)
        flash("Eligibility criterion added.", "success")
    return redirect(url_for("admin.edit_scholarship", scholarship_id=scholarship_id))


@admin_bp.route("/scholarships/<int:scholarship_id>/criteria/<int:criterion_id>/delete", methods=["POST"])
@admin_required
def delete_criterion(scholarship_id, criterion_id):
    sm.delete_criterion(criterion_id, scholarship_id)
    flash("Eligibility criterion removed.", "info")
    return redirect(url_for("admin.edit_scholarship", scholarship_id=scholarship_id))


@admin_bp.route("/scholarships/<int:scholarship_id>/toggle", methods=["POST"])
@admin_required
def toggle_scholarship(scholarship_id):
    s = sm.get_scholarship(scholarship_id, include_sample=True)
    if s is None:
        abort(404)
    sm.set_scholarship_active(scholarship_id, not bool(s["is_active"]))
    flash("Scholarship visibility updated.", "success")
    return redirect(url_for("admin.scholarships"))


@admin_bp.route("/scholarships/<int:scholarship_id>/delete", methods=["POST"])
@admin_required
def delete_scholarship(scholarship_id):
    if sm.get_scholarship(scholarship_id, include_sample=True) is None:
        abort(404)
    sm.delete_scholarship(scholarship_id)
    flash("Scholarship record deleted.", "info")
    return redirect(url_for("admin.scholarships"))
