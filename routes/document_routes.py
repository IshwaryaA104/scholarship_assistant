"""routes/document_routes.py - Module 5: Document Upload, Verification & Aadhaar Status.

/documents/                           list documents with upload & verification statuses
/documents/<doc_type_id>/upload (POST) upload or re-upload one document (runs optional OCR check)
/documents/file/<row_id>        (GET)  secure preview/download (owner or admin only)
/documents/aadhaar/request      (POST) request Aadhaar verification-pending workflow
/documents/<doc_type_id>/status (POST) legacy self-mark toggle ('available'/'missing' only)
"""
from flask import (
    Blueprint,
    abort,
    flash,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)

from services import document_service as ds
from services import ocr_service
from services import verification_service as vs
from utils.decorators import login_required

document_bp = Blueprint("documents", __name__, url_prefix="/documents")


@document_bp.route("/")
@login_required
def index():
    user_id = session.get("user_id")
    return render_template(
        "documents/documents.html",
        documents=ds.list_documents(user_id),
        summary=ds.summary(user_id),
        aadhaar=vs.get_student_aadhaar_status(user_id),
        issuer_info=vs.issuer_api_status(),
        ocr_info=ocr_service.ocr_status_info(),
    )


@document_bp.route("/<int:document_type_id>/upload", methods=["POST"])
@login_required
def upload(document_type_id):
    user_id = session.get("user_id")
    file_storage = request.files.get("document_file")
    ok, message, status = ds.upload_document(user_id, document_type_id, file_storage)
    if not ok:
        flash(message, "danger")
    elif status == "rejected":
        flash(message, "warning")
    else:
        flash(message, "success")
    return redirect(url_for("documents.index"))


@document_bp.route("/file/<int:doc_row_id>")
@login_required
def view_file(doc_row_id):
    user_id = session.get("user_id")
    is_admin = bool(session.get("is_admin"))
    resolved = ds.resolve_file_for_user(doc_row_id, user_id, is_admin=is_admin)
    if resolved is None:
        abort(404)
    filepath, download_name, mime_type = resolved
    as_attachment = request.args.get("download") == "1"
    return send_file(
        filepath,
        mimetype=mime_type,
        as_attachment=as_attachment,
        download_name=download_name,
    )


@document_bp.route("/aadhaar/request", methods=["POST"])
@login_required
def request_aadhaar():
    user_id = session.get("user_id")
    _, message = vs.request_aadhaar_verification(user_id)
    flash(message, "info")
    return redirect(url_for("documents.index"))


@document_bp.route("/<int:document_type_id>/status", methods=["POST"])
@login_required
def update_status(document_type_id):
    """Legacy endpoint kept for compatibility; NEVER allows self-marking as verified."""
    user_id = session.get("user_id")
    status = request.form.get("status", "")
    if ds.set_status(user_id, document_type_id, status):
        flash("Checklist note updated. Upload a file for official verification.", "info")
    else:
        flash("Invalid status. Upload a file for verification.", "danger")
    return redirect(url_for("documents.index"))
