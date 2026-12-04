"""
config.py - Central configuration for the application.
Used by app.py (create_app) and database/db.py.
Secrets come from environment variables; the fallback is for local development only.
"""
import os

BASE_DIR = os.path.abspath(os.path.dirname(__file__))


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-change-me-in-production")
    DATABASE = os.environ.get("DATABASE_PATH", os.path.join(BASE_DIR, "database", "scholarship.db"))
    SCHEMA_FILE = os.path.join(BASE_DIR, "database", "schema.sql")
    SEED_DIR = os.path.join(BASE_DIR, "database", "seed")

    # Uploads (used in later phases for document files)
    UPLOAD_FOLDER = os.path.join(BASE_DIR, "uploads")
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024          # 5 MB
    ALLOWED_EXTENSIONS = {"pdf", "png", "jpg", "jpeg"}

    # Session / cookie safety
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    PERMANENT_SESSION_LIFETIME = 60 * 60 * 8      # 8 hours

    # Password policy
    MIN_PASSWORD_LENGTH = 8


class TestConfig(Config):
    TESTING = True
    DATABASE = ":memory:"        # replaced by a temp file in tests
