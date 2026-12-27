"""routes/profile_routes.py - view and edit the student profile (Module 2).
Uses models/profile_model.py and utils/validators.py."""
from flask import Blueprint, render_template, request, redirect, url_for, session, flash
from models import profile_model
from utils.decorators import login_required
from utils import validators as v

profile_bp = Blueprint("profile", __name__, url_prefix="/profile")


def _options():
    return dict(genders=v.GENDERS, courses=v.COURSES, college_types=v.COLLEGE_TYPES,
                categories=v.CATEGORIES, states=v.STATES)


@profile_bp.route("/", methods=["GET"])
@login_required
def view_profile():
    profile = profile_model.get_profile(session["user_id"])
    percent, missing = profile_model.profile_completeness(profile)
    return render_template("profile/profile.html", profile=dict(profile) if profile else {}, percent=percent,
                           missing=missing, editing=False, **_options())


@profile_bp.route("/edit", methods=["GET", "POST"])
@login_required
def edit_profile():
    user_id = session["user_id"]
    if request.method == "POST":
        data, errors = v.clean_profile_form(request.form)
        if errors:
            for e in errors:
                flash(e, "danger")
            percent, missing = profile_model.profile_completeness(None)
            # redisplay what the student typed (raw form values)
            return render_template("profile/profile.html", profile=request.form.to_dict(), percent=percent,
                                   missing=missing, editing=True, **_options()), 400
        profile_model.save_profile(user_id, data)
        flash("Profile saved successfully.", "success")
        return redirect(url_for("profile.view_profile"))
    profile = profile_model.get_profile(user_id)
    percent, missing = profile_model.profile_completeness(profile)
    return render_template("profile/profile.html", profile=dict(profile) if profile else {}, percent=percent,
                           missing=missing, editing=True, **_options())
