"""
app.py - Application factory.
Run with:  python app.py
"""
import os
import secrets

from flask import Flask, render_template, request, session, abort

from config import Config
from database import db


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    # Database: closes the connection after every request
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

    # ---- Blueprints -------------------------------------------------------
    from routes.auth_routes import auth_bp
    from routes.dashboard_routes import main_bp, dashboard_bp
    from routes.profile_routes import profile_bp
    from routes.scholarship_routes import scholarship_bp
    from routes.recommendation_routes import recommendation_bp
    from routes.document_routes import document_bp 
    from routes.readiness_routes import readiness_bp
    from routes.deadline_routes import deadline_bp
    from routes.assistant_routes import assistant_bp          # <-- add with the other imports           # <-- add with the other imports
        

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(profile_bp)
    app.register_blueprint(scholarship_bp)
    app.register_blueprint(recommendation_bp)
    app.register_blueprint(document_bp)
    app.register_blueprint(readiness_bp)  
    app.register_blueprint(deadline_bp)                        # <-- add with the other register lines                   
    app.register_blueprint(assistant_bp)                       # <-- add the assistant blueprint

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
        return render_template("error.html", code=500), 500

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=True)