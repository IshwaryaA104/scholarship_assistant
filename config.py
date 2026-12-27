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
    if val is None or not val.strip():
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


def _env_str(name, default):
    val = os.environ.get(name)
    if val is None or not val.strip():
        return default
    return val.strip()


def _env_int(name, default):
    val = os.environ.get(name)
    if val is None or not val.strip():
        return default
    try:
        return int(val.strip())
    except ValueError:
        return default


def _env_path(name, default):
    val = _env_str(name, default)
    if val == ":memory:":
        return val
    if not os.path.isabs(val):
        return os.path.abspath(os.path.join(BASE_DIR, val))
    return val


IS_RENDER = bool(os.environ.get("RENDER", "").strip())


class Config:
    SECRET_KEY = _env_str("SECRET_KEY", "dev-only-change-me-in-production")
    DATABASE = _env_path("DATABASE_PATH", os.path.join(BASE_DIR, "database", "scholarship.db"))
    SCHEMA_FILE = os.path.join(BASE_DIR, "database", "schema.sql")
    SEED_DIR = os.path.join(BASE_DIR, "database", "seed")

    # Automatic non-destructive DB bootstrap (safe for Render free tier without Shell)
    AUTO_SEED_SCHOLARSHIPS = _env_bool("AUTO_SEED_SCHOLARSHIPS", True)

    # Optional one-time admin bootstrap from environment variables (never hardcoded)
    ADMIN_NAME = _env_str("ADMIN_NAME", "Administrator")
    ADMIN_EMAIL = (os.environ.get("ADMIN_EMAIL") or "").strip().lower() or None
    ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD") or None

    # Document uploads (stored outside /static so files are never publicly served)
    UPLOAD_FOLDER = _env_path("UPLOAD_FOLDER", os.path.join(BASE_DIR, "uploads"))
    MAX_CONTENT_LENGTH = max(1, _env_int("MAX_UPLOAD_MB", 5)) * 1024 * 1024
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
    NSP_PORTAL_URL = _env_str("NSP_PORTAL_URL", "https://scholarships.gov.in/")

    # Session / cookie safety (defaults to Secure on Render HTTPS, False on local HTTP)
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = _env_bool("SESSION_COOKIE_SECURE", IS_RENDER)
    PERMANENT_SESSION_LIFETIME = 60 * 60 * 8      # 8 hours

    # Password policy
    MIN_PASSWORD_LENGTH = 8


class TestConfig(Config):
    TESTING = True
    DATABASE = ":memory:"        # replaced by a temp file in tests
    OCR_ENABLED = False
    AUTO_SEED_SCHOLARSHIPS = False
    SESSION_COOKIE_SECURE = False
