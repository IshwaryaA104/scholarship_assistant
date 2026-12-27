"""models/profile_model.py - operations on `student_profiles`. Used by profile_routes.py
and later by the eligibility, recommendation and readiness services."""
from database.db import query_db, execute_db

PROFILE_FIELDS = [
    "gender", "course", "department", "year_of_study", "college_type", "cgpa",
    "annual_income", "category", "state", "is_disabled", "first_graduate", "consent_given",
]

# Fields counted for "profile completeness" in the readiness score.
# Income, category, disability and first-graduate are optional/sensitive, so a blank
# answer is still valid; they count only if the student chose to answer them.
CORE_FIELDS = ["course", "department", "year_of_study", "college_type", "cgpa", "state"]
OPTIONAL_FIELDS = ["gender", "annual_income", "category", "is_disabled", "first_graduate"]


def get_profile(user_id):
    return query_db("SELECT * FROM student_profiles WHERE user_id = ?", (user_id,), one=True)


def save_profile(user_id, data):
    """Insert or update the profile (upsert)."""
    values = [data.get(f) for f in PROFILE_FIELDS]
    if get_profile(user_id) is None:
        cols = ", ".join(["user_id"] + PROFILE_FIELDS)
        marks = ", ".join(["?"] * (len(PROFILE_FIELDS) + 1))
        execute_db(f"INSERT INTO student_profiles ({cols}) VALUES ({marks})", [user_id] + values)
    else:
        sets = ", ".join(f"{f} = ?" for f in PROFILE_FIELDS)
        execute_db(f"UPDATE student_profiles SET {sets}, updated_at = datetime('now') WHERE user_id = ?",
                   values + [user_id])


def profile_completeness(profile):
    """
    Return (percent, missing_field_names).
    Core fields carry 70% weight, optional fields 30%, so skipping a sensitive
    optional field only lowers completeness slightly. Fully explained in Phase 4.
    """
    if profile is None:
        return 0.0, CORE_FIELDS + OPTIONAL_FIELDS
    missing = [f for f in CORE_FIELDS + OPTIONAL_FIELDS if profile[f] is None or profile[f] == ""]
    core_done = sum(1 for f in CORE_FIELDS if f not in missing) / len(CORE_FIELDS)
    opt_done = sum(1 for f in OPTIONAL_FIELDS if f not in missing) / len(OPTIONAL_FIELDS)
    return round((0.7 * core_done + 0.3 * opt_done) * 100, 1), missing
