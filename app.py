"""
app.py - Application factory.
Run locally with:      python app.py
Run in production:     gunicorn app:app
"""
import os
import secrets

from flask import Flask, render_template, request, session, abort, jsonify
from werkzeug.middleware.proxy_fix import ProxyFix

from config import Config
from database import db


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    # Warn loudly on Render if SECRET_KEY is still the insecure development default
    if (
        os.environ.get("RENDER")
        and app.config.get("SECRET_KEY") == "dev-only-change-me-in-production"
    ):
        app.logger.warning(
            "SECRET_KEY environment variable is not set on Render. "
            "Set a strong random SECRET_KEY in the Render dashboard."
        )

    # Respect X-Forwarded-* headers from Render's HTTPS reverse proxy
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)

    upload_folder = app.config.get("UPLOAD_FOLDER")
    if upload_folder:
        os.makedirs(upload_folder, exist_ok=True)

    # Database: ensures tables/reference data exist and closes connections per request
    db.init_app(app)

    # ---- CSRF protection --------------------------------------------------
    # Uses Flask-WTF when it is installed (it provides csrf_token() itself).
    # Otherwise a small built-in version is used.
    try:
        from flask_wtf.csrf import CSRFProtect
        CSRFProtect(app)
    except ImportError:
        def _csrf_token():
            if "_csrf_token" not in session:
                session["_csrf_token"] = secrets.token_hex(16)
            return session["_csrf_token"]

        app.jinja_env.globals["csrf_token"] = _csrf_token

        @app.before_request
        def _check_csrf():
            if request.method == "POST":
                sent = request.form.get("csrf_token", "")
                if not sent or sent != session.get("_csrf_token"):
                    abort(400)

    # ---- Health check (for Render & uptime verification) ------------------
    @app.route("/health")
    def health():
        try:
            db.query_db("SELECT 1 FROM users LIMIT 1", one=True)
            sch = db.query_db(
                "SELECT COUNT(*) AS c FROM scholarships WHERE is_active = 1 AND is_sample = 0",
                one=True,
            )
            docs = db.query_db("SELECT COUNT(*) AS c FROM document_types", one=True)
            return jsonify({
                "status": "ok",
                "database": "ok",
                "users_table": "ok",
                "active_scholarships": sch["c"],
                "document_types": docs["c"],
            }), 200
        except Exception:
            app.logger.exception("Health check failed")
            return jsonify({"status": "error", "database": "unavailable"}), 500

    # ---- Blueprints -------------------------------------------------------
    from routes.auth_routes import auth_bp
    from routes.dashboard_routes import main_bp, dashboard_bp
    from routes.profile_routes import profile_bp
    from routes.scholarship_routes import scholarship_bp
    from routes.recommendation_routes import recommendation_bp
    from routes.document_routes import document_bp
    from routes.readiness_routes import readiness_bp
    from routes.deadline_routes import deadline_bp
    from routes.assistant_routes import assistant_bp
    from routes.admin_routes import admin_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(profile_bp)
    app.register_blueprint(scholarship_bp)
    app.register_blueprint(recommendation_bp)
    app.register_blueprint(document_bp)
    app.register_blueprint(readiness_bp)
    app.register_blueprint(deadline_bp)
    app.register_blueprint(assistant_bp)
    app.register_blueprint(admin_bp)

    # ---- Error pages ------------------------------------------------------
    @app.errorhandler(400)
    @app.errorhandler(403)
    @app.errorhandler(404)
    @app.errorhandler(405)
    @app.errorhandler(413)
    def handle_client_error(e):
        return render_template("error.html", code=e.code,
                               description=getattr(e, "description", None)), e.code

    @app.errorhandler(500)
    def handle_server_error(e):
        app.logger.exception("Unhandled 500 error: %s", e)
        return render_template("error.html", code=500), 500

    return app


app = create_app()

if __name__ == "__main__":
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "5000"))
    debug = os.environ.get("FLASK_DEBUG", "0").strip().lower() in ("1", "true", "yes", "on")
    app.run(host=host, port=port, debug=debug)