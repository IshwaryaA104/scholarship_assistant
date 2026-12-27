"""
config.py - Central configuration for the application.
Used by app.py (create_app) and database/db.py.
Secrets and optional integration flags come from environment variables.
"""
import os

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

BASE_DIR = os.path.abspath(os.path.dirname(__file__))


def _env_bool(name, default=False):
    val = os.environ.get(name)
    if val is None:
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-change-me-in-production")
    DATABASE = os.environ.get("DATABASE_PATH", os.path.join(BASE_DIR, "database", "scholarship.db"))
    SCHEMA_FILE = os.path.join(BASE_DIR, "database", "schema.sql")
    SEED_DIR = os.path.join(BASE_DIR, "database", "seed")

    # Document uploads (stored outside /static so files are never publicly served)
    UPLOAD_FOLDER = os.environ.get("UPLOAD_FOLDER", os.path.join(BASE_DIR, "uploads"))
    MAX_CONTENT_LENGTH = int(os.environ.get("MAX_UPLOAD_MB", "5")) * 1024 * 1024
    ALLOWED_EXTENSIONS = {"pdf", "png", "jpg", "jpeg"}

    # Optional OCR configuration (requires Tesseract binary on the host)
    OCR_ENABLED = _env_bool("OCR_ENABLED", True)
    TESSERACT_CMD = os.environ.get("TESSERACT_CMD", "").strip() or None

    # External authorized verification integrations (DISABLED by default).
    # Do NOT enable unless you hold official authorization and real credentials.
    AADHAAR_PROVIDER_ENABLED = _env_bool("AADHAAR_PROVIDER_ENABLED", False)
    AADHAAR_PROVIDER_NAME = os.environ.get("AADHAAR_PROVIDER_NAME", "").strip() or None
    AADHAAR_PROVIDER_API_URL = os.environ.get("AADHAAR_PROVIDER_API_URL", "").strip() or None
    AADHAAR_PROVIDER_API_KEY = os.environ.get("AADHAAR_PROVIDER_API_KEY", "").strip() or None

    ISSUER_API_ENABLED = _env_bool("ISSUER_API_ENABLED", False)
    ISSUER_API_URL = os.environ.get("ISSUER_API_URL", "").strip() or None
    ISSUER_API_KEY = os.environ.get("ISSUER_API_KEY", "").strip() or None

    # Official National Scholarship Portal reference URL
    NSP_PORTAL_URL = os.environ.get("NSP_PORTAL_URL", "https://scholarships.gov.in/")

    # Session / cookie safety
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = _env_bool("SESSION_COOKIE_SECURE", False)
    PERMANENT_SESSION_LIFETIME = 60 * 60 * 8      # 8 hours

    # Password policy
    MIN_PASSWORD_LENGTH = 8


class TestConfig(Config):
    TESTING = True
    DATABASE = ":memory:"        # replaced by a temp file in tests
    OCR_ENABLED = False
