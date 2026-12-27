"""
services/readiness_service.py - Module 6: Scholarship Readiness Gap Analyzer.

Readiness score (0-100) = weighted sum of four explainable components:
    eligibility 40%  | documents 35%  | profile 15%  | timing 10%
If any mandatory eligibility condition is not met, the score is capped at 49.
The result also contains a prioritised action plan telling the student what
to fix first. This is a preparation guide, not an official decision.
"""
from models import profile_model
from services import eligibility_service as es
from services import document_service as ds

WEIGHTS = {"eligibility": 40, "documents": 35, "profile": 15, "timing": 10}
COMPONENT_LABELS = {
    "eligibility": "Eligibility match",
    "documents": "Documents ready",
    "profile": "Profile completeness",
    "timing": "Time before deadline",
}
NOT_ELIGIBLE_CAP = 49
PRIORITY_ORDER = {"high": 0, "medium": 1, "low": 2}


def _level(score, is_closed):
    if is_closed:
        return "Closed", "muted"
    if score >= 80:
        return "Ready", "success"
    if score >= 50:
        return "Almost ready", "warning"
    return "Not ready", "danger"


def _timing_score(days_left, is_closed):
    if is_closed:
        return 0
    if days_left is None:
        return 70           # no deadline listed: neutral
    if days_left <= 3:
        return 30
    if days_left <= 7:
        return 60
    if days_left <= 14:
        return 80
    return 100


def _field_label(name):
    return es.FIELD_LABELS.get(name, name.replace("_", " ").title())


def _build_actions(report, docs, profile_missing, has_profile):
    actions = []
    days = report["days_left"]

    if report["is_closed"]:
        actions.append({
            "priority": "high", "title": "This deadline has passed",
            "detail": "Check the official website for the next application cycle.",
            "endpoint": None, "link_label": None})

    for c in report["not_met"]:
        if c["mandatory"]:
            actions.append({
                "priority": "high",
                "title": f"Mandatory condition not met: {c['label']}",
                "detail": c["explanation"] + " Documents cannot fix this, so consider other scholarships.",
                "endpoint": "recommendations.index", "link_label": "See other scholarships"})

    for c in report["unknown"]:
        if c["mandatory"]:
            actions.append({
                "priority": "high",
                "title": f"Add your {c['label'].lower()}",
                "detail": "This mandatory condition can't be checked until your profile has this information.",
                "endpoint": "profile.edit_profile", "link_label": "Update profile"})

    for d in docs["missing"]:
        tip = d.get("how_to_get") or "Upload this document so it can be verified."
        d_status = d.get("status", "missing")
        if d_status == "rejected":
            reason = d.get("rejection_reason") or "Please upload a clearer or correct copy."
            actions.append({
                "priority": "high" if d["mandatory"] else "medium",
                "title": f"Re-upload rejected document: {d['name']}",
                "detail": f"Reason: {reason}",
                "endpoint": "documents.index", "link_label": "Re-upload document"})
        elif d_status == "pending":
            actions.append({
                "priority": "medium" if d["mandatory"] else "low",
                "title": f"Awaiting verification: {d['name']}",
                "detail": "Uploaded and waiting for administrator or issuer verification.",
                "endpoint": "documents.index", "link_label": "Check document status"})
        elif d_status == "available":
            actions.append({
                "priority": "high" if d["mandatory"] else "low",
                "title": f"Upload for verification: {d['name']}",
                "detail": "Currently self-marked only (unverified). Upload a file to verify it.",
                "endpoint": "documents.index", "link_label": "Upload document"})
        else:
            actions.append({
                "priority": "high" if d["mandatory"] else "low",
                "title": ("Upload your " if d["mandatory"] else "Optional: upload your ") + d["name"],
                "detail": tip,
                "endpoint": "documents.index", "link_label": "Upload in My Documents"})

    if days is not None and 0 <= days <= 7 and not report["is_closed"]:
        actions.append({
            "priority": "high",
            "title": f"Deadline in {days} day{'' if days == 1 else 's'}",
            "detail": "Finish your documents and apply as soon as possible.",
            "endpoint": None, "link_label": None})

    if has_profile:
        for f in profile_missing:
            if f in profile_model.CORE_FIELDS:
                actions.append({
                    "priority": "medium",
                    "title": f"Complete your profile: {_field_label(f)}",
                    "detail": "A complete profile gives more accurate eligibility results.",
                    "endpoint": "profile.edit_profile", "link_label": "Update profile"})
    else:
        actions.append({
            "priority": "medium", "title": "Create your profile",
            "detail": "Your profile is needed to check eligibility.",
            "endpoint": "profile.edit_profile", "link_label": "Create profile"})

    for c in report["not_met"]:
        if not c["mandatory"]:
            actions.append({
                "priority": "low",
                "title": f"Preferred condition not met: {c['label']}",
                "detail": "Optional, so you can still apply.",
                "endpoint": None, "link_label": None})

    actions.sort(key=lambda a: PRIORITY_ORDER[a["priority"]])
    return actions


def _analyze(user_id, report, profile_pct, profile_missing, has_profile):
    s = report["scholarship"]
    docs = ds.scholarship_document_report(user_id, s["id"])

    scores = {
        "eligibility": report["match_score"],
        "documents": docs["percent"],
        "profile": round(profile_pct),
        "timing": _timing_score(report["days_left"], report["is_closed"]),
    }
    components = []
    total = 0.0
    for key, weight in WEIGHTS.items():
        points = scores[key] * weight / 100
        total += points
        components.append({
            "key": key, "label": COMPONENT_LABELS[key],
            "score": scores[key], "weight": weight, "points": round(points, 1)})

    score = round(total)
    capped = False
    if report["status"] == "not_eligible" and score > NOT_ELIGIBLE_CAP:
        score = NOT_ELIGIBLE_CAP
        capped = True

    level, tone = _level(score, report["is_closed"])
    return {
        "scholarship": s,
        "score": score,
        "level": level,
        "tone": tone,
        "capped": capped,
        "components": components,
        "eligibility": report,
        "documents": docs,
        "actions": _build_actions(report, docs, profile_missing, has_profile),
        "days_left": report["days_left"],
        "is_closed": report["is_closed"],
        "disclaimer": es.DISCLAIMER,
    }


def _profile_info(user_id):
    profile = profile_model.get_profile(user_id)
    pct, missing = profile_model.profile_completeness(profile)
    return profile, pct, missing


def analyze_scholarship(user_id, scholarship_id):
    """Full readiness analysis for one scholarship, or None if it doesn't exist."""
    report = es.report_for_user(user_id, scholarship_id)
    if report is None:
        return None
    profile, pct, missing = _profile_info(user_id)
    return _analyze(user_id, report, pct, missing, profile is not None)


def analyze_all(user_id):
    """Readiness for every active scholarship: open ones first, highest score first."""
    profile, pct, missing = _profile_info(user_id)
    results = [_analyze(user_id, r, pct, missing, profile is not None)
               for r in es.recommend_for_user(user_id)]
    results.sort(key=lambda a: (a["is_closed"], -a["score"]))
    return results


def overview(user_id):
    """Short summary for the dashboard card."""
    results = [a for a in analyze_all(user_id) if not a["is_closed"]]
    if not results:
        return {"count": 0, "best": None, "average": 0, "ready": 0}
    return {
        "count": len(results),
        "best": results[0],
        "average": round(sum(a["score"] for a in results) / len(results)),
        "ready": sum(1 for a in results if a["level"] == "Ready"),
    }