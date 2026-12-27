"""
services/eligibility_service.py - Modules 3 & 4: explainable eligibility checking
and personalised scholarship recommendations.

How it works
------------
1. Every row in `eligibility_criteria` (field, operator, value, is_mandatory)
   is compared with the student's profile.
2. Each criterion becomes "met", "not_met" or "unknown" (profile info missing
   or the rule could not be read). Unknown is NOT treated as a failure.
3. Overall status:
     - not_eligible : at least one mandatory criterion is not met
     - needs_info   : no mandatory failures, but some mandatory info is missing
     - eligible     : every mandatory criterion is met
4. Match score (explainable): mandatory criteria count 2 points, optional
   criteria count 1 point; score = points met / total points * 100.

Used by: routes (recommendations / eligibility pages), readiness service,
dashboard. Reads: models/profile_model.py, models/scholarship_model.py.

IMPORTANT: results are a preparation guide, never an official decision.
"""
import json
from datetime import date, datetime

from models import profile_model, scholarship_model

DISCLAIMER = (
    "This is an automated preparation check based on the scholarship criteria stored in this "
    "application. It is not an official decision and does not guarantee approval. "
    "Always verify final eligibility, deadlines, and documents on the official portal "
    "(e.g., https://scholarships.gov.in/)."
)

# ---------------------------------------------------------------------------
# Field and operator vocabulary
# ---------------------------------------------------------------------------
FIELD_ALIASES = {
    "income": "annual_income", "family_income": "annual_income",
    "annual_family_income": "annual_income",
    "marks": "cgpa", "gpa": "cgpa",
    "year": "year_of_study", "academic_year": "year_of_study", "current_year": "year_of_study",
    "community": "category", "caste_category": "category", "social_category": "category",
    "disability": "is_disabled", "disabled": "is_disabled", "pwd": "is_disabled",
    "first_generation": "first_graduate", "first_gen": "first_graduate",
    "first_generation_graduate": "first_graduate",
    "dept": "department",
}

FIELD_LABELS = {
    "cgpa": "CGPA",
    "annual_income": "Family annual income",
    "year_of_study": "Year of study",
    "category": "Community / category",
    "state": "State",
    "course": "Course",
    "department": "Department",
    "college_type": "College type",
    "gender": "Gender",
    "is_disabled": "Person with disability",
    "first_graduate": "First graduate in family",
}

NUMERIC_FIELDS = {"cgpa", "annual_income", "year_of_study"}
BOOLEAN_FIELDS = {"is_disabled", "first_graduate"}

OPERATOR_ALIASES = {
    ">=": "gte", "gte": "gte", "min": "gte", "minimum": "gte", "at_least": "gte",
    "<=": "lte", "lte": "lte", "max": "lte", "maximum": "lte", "at_most": "lte",
    ">": "gt", "gt": "gt", "<": "lt", "lt": "lt",
    "==": "eq", "=": "eq", "eq": "eq", "equals": "eq", "is": "eq",
    "!=": "ne", "<>": "ne", "ne": "ne", "not_equals": "ne",
    "in": "in", "one_of": "in", "any_of": "in",
    "not_in": "not_in", "not in": "not_in", "none_of": "not_in",
    "between": "between", "range": "between",
    "is_true": "is_true", "true": "is_true", "yes": "is_true",
    "is_false": "is_false", "false": "is_false", "no": "is_false",
}

OPERATOR_WORDS = {
    "gte": "at least", "lte": "at most", "gt": "more than", "lt": "less than",
    "eq": "must be", "ne": "must not be", "in": "must be one of",
    "not_in": "must not be one of", "between": "between",
    "is_true": "must be", "is_false": "must be",
}

STATUS_META = {
    "eligible":     {"label": "Eligible",        "tone": "success", "order": 0},
    "needs_info":   {"label": "Needs more info", "tone": "warning", "order": 1},
    "not_eligible": {"label": "Not eligible",    "tone": "danger",  "order": 2},
}


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def _row_to_dict(row):
    """sqlite3.Row / dict / None -> plain dict."""
    if row is None:
        return {}
    if isinstance(row, dict):
        return dict(row)
    try:
        return dict(row)
    except (TypeError, ValueError):
        return {}


def _to_float(value):
    if value is None or isinstance(value, bool):
        return float(value) if isinstance(value, bool) else None
    try:
        return float(str(value).replace(",", "").strip())
    except ValueError:
        return None


def _bool_value(value):
    """1 / 0 / None from things like 1, '1', 'yes', 'true', 0, 'no', None."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return 1 if value else 0
    text = str(value).strip().lower()
    if text in ("1", "1.0", "yes", "y", "true", "t"):
        return 1
    if text in ("0", "0.0", "no", "n", "false", "f"):
        return 0
    return None


def _parse_list(value):
    """'SC,ST' / 'SC|ST' / 'SC; ST' / 'SC/ST' / '["SC","ST"]' -> ['SC', 'ST']."""
    if value is None:
        return []
    text = str(value).strip()
    if text.startswith("["):
        try:
            return [str(x).strip() for x in json.loads(text) if str(x).strip()]
        except (ValueError, TypeError):
            text = text.strip("[]")
    for sep in ("|", ";", ","):
        if sep in text:
            return [part.strip().strip("'\"") for part in text.split(sep) if part.strip()]
    if "/" in text and "http" not in text.lower():
        parts = [part.strip().strip("'\"") for part in text.split("/") if part.strip()]
        if len(parts) > 1:
            return parts
    return [text.strip("'\"")] if text else []


def _same(a, b):
    """Equality that treats '2' and 2.0 as equal and ignores case for text."""
    fa, fb = _to_float(a), _to_float(b)
    if fa is not None and fb is not None:
        return fa == fb
    return str(a).strip().casefold() == str(b).strip().casefold()


def _fmt_inr(amount):
    """Indian digit grouping: 250000 -> '₹2,50,000'."""
    n = int(round(amount))
    sign = "-" if n < 0 else ""
    digits = str(abs(n))
    if len(digits) > 3:
        head, tail = digits[:-3], digits[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        digits = ",".join(groups) + "," + tail
    return f"{sign}₹{digits}"


def _fmt_value(field, value):
    """Human-friendly display of a single value for a given field."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return "Not provided"
    if field in BOOLEAN_FIELDS:
        b = _bool_value(value)
        return "Yes" if b == 1 else "No" if b == 0 else str(value)
    if field in NUMERIC_FIELDS:
        num = _to_float(value)
        if num is None:
            return str(value)
        if field == "annual_income":
            return _fmt_inr(num)
        if field == "year_of_study":
            return f"Year {int(num)}"
        return f"{num:g}"
    return str(value).strip()


def days_until(date_text):
    """Days from today until a 'YYYY-MM-DD' date (negative if passed, None if unknown)."""
    if not date_text:
        return None
    if isinstance(date_text, (date, datetime)):
        target = date_text.date() if isinstance(date_text, datetime) else date_text
    else:
        try:
            target = datetime.strptime(str(date_text)[:10], "%Y-%m-%d").date()
        except ValueError:
            return None
    return (target - date.today()).days


# ---------------------------------------------------------------------------
# Criterion evaluation
# ---------------------------------------------------------------------------
def _requirement_text(field, op, rule_value, label):
    words = OPERATOR_WORDS.get(op, "")
    if op in ("is_true", "is_false"):
        return f"{label} {words} {'Yes' if op == 'is_true' else 'No'}"
    if op in ("in", "not_in"):
        options = ", ".join(_fmt_value(field, v) for v in _parse_list(rule_value))
        return f"{label} {words}: {options}"
    if op == "between":
        parts = _parse_list(rule_value)
        if len(parts) == 2:
            return f"{label} between {_fmt_value(field, parts[0])} and {_fmt_value(field, parts[1])}"
    return f"{label} {words} {_fmt_value(field, rule_value)}".strip()


def _compare(field, op, student, rule_value):
    """Return True / False, or None if the rule value can't be interpreted."""
    if op == "is_true":
        return _bool_value(student) == 1
    if op == "is_false":
        return _bool_value(student) == 0

    if op in ("gte", "lte", "gt", "lt"):
        s, target = _to_float(student), _to_float(rule_value)
        if s is None or target is None:
            return None
        return {"gte": s >= target, "lte": s <= target,
                "gt": s > target, "lt": s < target}[op]

    if op == "between":
        parts = [_to_float(p) for p in _parse_list(rule_value)]
        s = _to_float(student)
        if len(parts) != 2 or None in parts or s is None:
            return None
        low, high = min(parts), max(parts)
        return low <= s <= high

    if op in ("eq", "ne"):
        if field in BOOLEAN_FIELDS:
            target = _bool_value(rule_value)
            if target is None:
                return None
            equal = _bool_value(student) == target
        else:
            if str(rule_value or "").strip().lower() in ("all", "any", "*"):
                return True if op == "eq" else False
            options = _parse_list(rule_value)
            if len(options) > 1:   # "eq" written with a list behaves like "in"
                equal = any(_same(student, o) for o in options)
            else:
                equal = _same(student, rule_value)
        return equal if op == "eq" else not equal

    if op in ("in", "not_in"):
        options = _parse_list(rule_value)
        if not options:
            return None
        if any(o.strip().lower() in ("all", "any", "*") for o in options):
            return True if op == "in" else False
        found = any(_same(student, o) for o in options)
        return found if op == "in" else not found

    return None


def evaluate_criterion(profile, criterion):
    """Check one eligibility criterion against a profile dict. Returns a result dict."""
    c = _row_to_dict(criterion)
    raw_field = str(c.get("field") or "").strip().lower()
    field = FIELD_ALIASES.get(raw_field, raw_field)
    raw_op = str(c.get("operator") or "").strip().lower()
    op = OPERATOR_ALIASES.get(raw_op)
    rule_value = c.get("value")
    mandatory_flag = _bool_value(c.get("is_mandatory"))
    mandatory = True if mandatory_flag is None else bool(mandatory_flag)
    label = FIELD_LABELS.get(field, field.replace("_", " ").title() or "Criterion")

    student_raw = profile.get(field) if profile else None
    if field in BOOLEAN_FIELDS:
        student = _bool_value(student_raw)
    elif field in NUMERIC_FIELDS:
        student = _to_float(student_raw)
    else:
        student = None if student_raw is None or str(student_raw).strip() == "" else str(student_raw).strip()

    requirement = (_requirement_text(field, op, rule_value, label) if op
                   else f"{label}: {rule_value}")
    student_text = _fmt_value(field, student_raw)

    result = {
        "id": c.get("id"),
        "field": field,
        "label": label,
        "operator": raw_op,
        "rule_value": rule_value,
        "mandatory": mandatory,
        "requirement": requirement,
        "description": c.get("description") or "",
        "student_value": student_text,
        "status": "unknown",
        "explanation": "",
    }

    if op is None:
        result["explanation"] = (f"This rule ({raw_op or 'no operator'}) can't be checked "
                                 f"automatically. Please read the official criteria.")
        return result

    # Wildcard rule (e.g. category = "All" or state in "All") applies even if optional field is blank
    if op in ("eq", "in"):
        opts = _parse_list(rule_value)
        if opts and any(o.strip().lower() in ("all", "any", "*") for o in opts):
            result["status"] = "met"
            result["explanation"] = f"Open to all ({label}). ✓ Condition met."
            return result

    if student is None:
        result["explanation"] = (f"Required: {requirement}. Add your {label.lower()} "
                                 f"to your profile so this can be checked.")
        return result

    outcome = _compare(field, op, student, rule_value)
    if outcome is None:
        result["explanation"] = (f"Required: {requirement}. The stored rule value could not "
                                 f"be read, so this needs a manual check.")
    elif outcome:
        result["status"] = "met"
        result["explanation"] = f"Required: {requirement}. Yours: {student_text}. ✓ Condition met."
    else:
        result["status"] = "not_met"
        extra = " This is a mandatory condition." if mandatory else " This is a preferred (optional) condition."
        result["explanation"] = f"Required: {requirement}. Yours: {student_text}. ✗ Not met.{extra}"
    return result


# ---------------------------------------------------------------------------
# Scholarship-level analysis
# ---------------------------------------------------------------------------
def check_scholarship(profile, scholarship, criteria=None):
    """Full explainable eligibility report for one scholarship."""
    profile = _row_to_dict(profile)
    s = _row_to_dict(scholarship)
    if criteria is None:
        criteria = scholarship_model.get_criteria(s.get("id")) or []

    results = [evaluate_criterion(profile, c) for c in criteria]
    met = [r for r in results if r["status"] == "met"]
    not_met = [r for r in results if r["status"] == "not_met"]
    unknown = [r for r in results if r["status"] == "unknown"]

    mandatory_failed = [r for r in not_met if r["mandatory"]]
    mandatory_unknown = [r for r in unknown if r["mandatory"]]
    mandatory_total = sum(1 for r in results if r["mandatory"])
    mandatory_met = sum(1 for r in met if r["mandatory"])

    if mandatory_failed:
        status = "not_eligible"
        summary = (f"{len(mandatory_failed)} mandatory condition(s) not met: "
                   + ", ".join(r["label"] for r in mandatory_failed) + ".")
    elif not results:
        status = "needs_info"
        summary = ("No structured eligibility criteria have been added for this scholarship yet. "
                   "Review the official guidelines before applying.")
    elif mandatory_unknown:
        status = "needs_info"
        summary = (f"You meet {mandatory_met} of {mandatory_total} mandatory condition(s). "
                   f"{len(mandatory_unknown)} need more information: "
                   + ", ".join(r["label"] for r in mandatory_unknown) + ".")
    else:
        status = "eligible"
        summary = f"You meet all {mandatory_total} mandatory condition(s)."
        optional_missed = [r for r in not_met if not r["mandatory"]]
        if optional_missed:
            summary += (" Optional preferences not met: "
                        + ", ".join(r["label"] for r in optional_missed) + ".")

    total_points = sum(2 if r["mandatory"] else 1 for r in results)
    earned = sum(2 if r["mandatory"] else 1 for r in met)
    match_score = round(earned * 100 / total_points) if total_points else 0

    days_left = days_until(s.get("closes_on"))
    app_status = (s.get("application_status") or "unknown").lower()
    is_closed = (days_left is not None and days_left < 0) or app_status == "closed"
    meta = STATUS_META[status]

    return {
        "scholarship": s,
        "criteria": results,
        "met": met,
        "not_met": not_met,
        "unknown": unknown,
        "status": status,
        "status_label": meta["label"],
        "tone": meta["tone"],
        "match_score": match_score,
        "summary": summary,
        "matching_reasons": [r["explanation"] for r in met],
        "failed_reasons": [r["explanation"] for r in not_met if r["mandatory"]],
        "missing_reasons": [r["explanation"] for r in unknown if r["mandatory"]],
        "days_left": days_left,
        "is_closed": is_closed,
        "is_verified_record": bool(s.get("is_verified")),
        "last_verified_on": s.get("last_verified_on"),
        "disclaimer": DISCLAIMER,
    }


def recommend(profile, include_not_eligible=True):
    """Evaluate all active non-sample scholarships and rank them for this profile."""
    profile = _row_to_dict(profile)
    scholarships = scholarship_model.get_all_scholarships(active_only=True, exclude_sample=True) or []
    reports = [check_scholarship(profile, s) for s in scholarships]
    if not include_not_eligible:
        reports = [r for r in reports if r["status"] != "not_eligible"]

    def sort_key(r):
        days = r["days_left"]
        deadline_rank = days if days is not None and days >= 0 else 10 ** 6
        return (
            r["is_closed"],
            0 if r["is_verified_record"] else 1,
            STATUS_META[r["status"]]["order"],
            -r["match_score"],
            deadline_rank,
        )

    return sorted(reports, key=sort_key)


def recommend_for_user(user_id, include_not_eligible=True):
    """Convenience wrapper used by routes: loads the profile, then recommends."""
    profile = profile_model.get_profile(user_id) if user_id is not None else None
    return recommend(profile, include_not_eligible=include_not_eligible)


def report_for_user(user_id, scholarship_id):
    """Eligibility report for one scholarship, or None if it doesn't exist."""
    scholarship = scholarship_model.get_scholarship(scholarship_id)
    if scholarship is None:
        return None
    profile = profile_model.get_profile(user_id) if user_id is not None else None
    return check_scholarship(profile, scholarship)


def summarize(reports):
    """Counts for dashboard cards."""
    return {
        "total": len(reports),
        "eligible": sum(1 for r in reports if r["status"] == "eligible"),
        "needs_info": sum(1 for r in reports if r["status"] == "needs_info"),
        "not_eligible": sum(1 for r in reports if r["status"] == "not_eligible"),
        "open": sum(1 for r in reports if not r["is_closed"]),
    }