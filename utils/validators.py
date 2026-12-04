"""
utils/validators.py - Input validation used by auth_routes.py and profile_routes.py.
Each function returns a list of error strings (empty list = valid).
"""
import re

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

GENDERS = ["Male", "Female", "Other", "Prefer not to say"]
COURSES = ["B.E.", "B.Tech", "B.Sc", "B.Com", "BCA", "B.A.", "Other"]
COLLEGE_TYPES = ["Government", "Aided", "Private", "Autonomous"]
CATEGORIES = ["General", "OBC", "BC", "MBC", "SC", "ST", "Other"]
STATES = [
    "Andhra Pradesh", "Karnataka", "Kerala", "Maharashtra", "Tamil Nadu", "Telangana",
    "Delhi", "Gujarat", "Rajasthan", "Uttar Pradesh", "West Bengal", "Other",
]


def validate_registration(full_name, email, password, confirm):
    errors = []
    if not full_name or len(full_name.strip()) < 2:
        errors.append("Please enter your full name.")
    if not email or not EMAIL_RE.match(email.strip()):
        errors.append("Please enter a valid email address.")
    errors += validate_password(password)
    if password != confirm:
        errors.append("Passwords do not match.")
    return errors


def validate_password(password, min_len=8):
    errors = []
    if not password or len(password) < min_len:
        errors.append(f"Password must be at least {min_len} characters long.")
    elif not (re.search(r"[A-Za-z]", password) and re.search(r"\d", password)):
        errors.append("Password must contain at least one letter and one number.")
    return errors


def _to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _to_int(value):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def clean_profile_form(form):
    """
    Convert raw form data into (clean_dict, errors).
    Sensitive fields (income, category) are optional: blank is stored as NULL.
    """
    errors, data = [], {}

    def choice(name, allowed, label, required=False):
        val = (form.get(name) or "").strip()
        if not val:
            if required:
                errors.append(f"{label} is required.")
            return None
        if val not in allowed:
            errors.append(f"Invalid value for {label}.")
            return None
        return val

    data["gender"] = choice("gender", GENDERS, "Gender")
    data["course"] = choice("course", COURSES, "Course", required=True)
    data["college_type"] = choice("college_type", COLLEGE_TYPES, "College type", required=True)
    data["category"] = choice("category", CATEGORIES, "Category")
    data["state"] = choice("state", STATES, "State", required=True)

    dept = (form.get("department") or "").strip()
    if not dept:
        errors.append("Department is required.")
    elif len(dept) > 80:
        errors.append("Department name is too long.")
    data["department"] = dept or None

    year = _to_int(form.get("year_of_study"))
    if year is None or not 1 <= year <= 6:
        errors.append("Current year of study must be between 1 and 6.")
    data["year_of_study"] = year

    cgpa = _to_float(form.get("cgpa"))
    if cgpa is None or not 0 <= cgpa <= 10:
        errors.append("CGPA must be a number between 0 and 10.")
    data["cgpa"] = round(cgpa, 2) if cgpa is not None else None

    income_raw = (form.get("annual_income") or "").strip()
    if income_raw:
        income = _to_int(income_raw)
        if income is None or income < 0 or income > 100_000_000:
            errors.append("Annual income must be a valid non-negative number.")
        data["annual_income"] = income
    else:
        data["annual_income"] = None

    # Yes/No fields: "1" = yes, "0" = no, blank = not answered
    for name in ("is_disabled", "first_graduate"):
        raw = (form.get(name) or "").strip()
        data[name] = 1 if raw == "1" else 0 if raw == "0" else None

    data["consent_given"] = 1 if form.get("consent") == "on" else 0
    if not data["consent_given"]:
        errors.append("Please tick the consent box so we can use your details for eligibility checks.")

    return data, errors
