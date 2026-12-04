"""routes/document_routes.py - Module 5: Document Manager pages.

/documents/                       list every document with its status
/documents/<id>/status  (POST)    mark one document available / missing
"""
from flask import Blueprint, render_template, request, redirect, url_for, session, flash

from services import document_service as ds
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
    )


@document_bp.route("/<int:document_type_id>/status", methods=["POST"])
@login_required
def update_status(document_type_id):
    user_id = session.get("user_id")
    status = request.form.get("status", "")

    if ds.set_status(user_id, document_type_id, status):
        flash("Document status updated.", "success")
    else:
        flash("Could not update that document. Please try again.", "danger")

    return redirect(url_for("documents.index"))