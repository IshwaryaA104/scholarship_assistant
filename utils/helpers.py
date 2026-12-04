"""utils/helpers.py - small shared helpers (dates, CSRF, safe redirects)."""
import secrets
from datetime import date, datetime
from flask import session


def today():
    return date.today()


def parse_date(value):
    """'2026-12-31' -> date, or None."""
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        return None


def days_until(value):
    """Days from today to an ISO date string. Negative = already passed. None if no date."""
    d = parse_date(value)
    return (d - today()).days if d else None


def generate_csrf_token():
    if "_csrf_token" not in session:
        session["_csrf_token"] = secrets.token_hex(16)
    return session["_csrf_token"]


def is_safe_next(target):
    """Allow only relative paths for ?next= redirects (prevents open redirect)."""
    return bool(target) and target.startswith("/") and not target.startswith("//")
