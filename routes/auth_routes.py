"""routes/auth_routes.py - register, login, logout, delete account.
Uses models/user_model.py and utils/validators.py. Session keys set here
(user_id, user_name, is_admin) are read by utils/decorators.py."""
import sqlite3
from flask import Blueprint, render_template, request, redirect, url_for, session, flash
from models import user_model
from utils.validators import validate_registration
from utils.helpers import is_safe_next
from utils.decorators import login_required

auth_bp = Blueprint("auth", __name__)


def _start_session(user):
    session.clear()                      # drop any old session data (prevents session fixation)
    session.permanent = True
    session["user_id"] = user["id"]
    session["user_name"] = user["full_name"]
    session["is_admin"] = bool(user["is_admin"])


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if session.get("user_id"):
        return redirect(url_for("dashboard.index"))
    if request.method == "POST":
        name = request.form.get("full_name", "")
        email = request.form.get("email", "")
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")
        errors = validate_registration(name, email, password, confirm)
        if not errors and user_model.get_user_by_email(email):
            errors.append("An account with this email already exists.")
        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template("auth/register.html", form={"full_name": name, "email": email}), 400
        try:
            user_id = user_model.create_user(name, email, password)
        except sqlite3.IntegrityError:
            flash("An account with this email already exists.", "danger")
            return render_template("auth/register.html", form={"full_name": name, "email": email}), 400
        _start_session(user_model.get_user_by_id(user_id))
        flash("Account created. Please complete your student profile.", "success")
        return redirect(url_for("profile.edit_profile"))
    return render_template("auth/register.html", form={})


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user_id"):
        return redirect(url_for("admin.dashboard") if session.get("is_admin") else url_for("dashboard.index"))
    if request.method == "POST":
        email = request.form.get("email", "")
        password = request.form.get("password", "")
        user = user_model.verify_login(email, password) if email and password else None
        if user is None:
            # same message for wrong email or wrong password (do not reveal which)
            flash("Invalid email or password.", "danger")
            return render_template("auth/login.html", form={"email": email}), 401
        _start_session(user)
        nxt = request.args.get("next")
        if is_safe_next(nxt):
            return redirect(nxt)
        return redirect(url_for("admin.dashboard") if session.get("is_admin") else url_for("dashboard.index"))
    return render_template("auth/login.html", form={})


@auth_bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("main.landing"))


@auth_bp.route("/account/delete", methods=["POST"])
@login_required
def delete_account():
    """Privacy feature: permanently delete the account and all linked data."""
    user_model.delete_user(session["user_id"])
    session.clear()
    flash("Your account and all stored data have been deleted.", "info")
    return redirect(url_for("main.landing"))
