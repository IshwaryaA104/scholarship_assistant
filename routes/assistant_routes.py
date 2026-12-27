"""routes/assistant_routes.py - Module 8: offline AI Scholarship Assistant.

/assistant/            chat page
/assistant/ask (POST)  answer one question as JSON
"""
from flask import Blueprint, render_template, request, session, jsonify, url_for

from services import assistant_service as asst
from utils.decorators import login_required

assistant_bp = Blueprint("assistant", __name__, url_prefix="/assistant")


@assistant_bp.route("/")
@login_required
def index():
    return render_template("assistant/assistant.html", suggestions=asst.SUGGESTIONS)


@assistant_bp.route("/ask", methods=["POST"])
@login_required
def ask():
    user_id = session.get("user_id")
    question = request.form.get("question", "")
    result = asst.answer(user_id, question)

    # Turn each {"endpoint", "params"} link into a real URL for the browser.
    links = []
    for link in result.get("links", []):
        try:
            href = url_for(link["endpoint"], **link.get("params", {}))
        except Exception:
            continue
        links.append({"label": link["label"], "href": href})

    return jsonify({
        "intent": result["intent"],
        "title": result["title"],
        "lines": result["lines"],
        "links": links,
        "suggestions": result.get("suggestions", []),
    })