"""
services/deadline_service.py - Module 7: deadline tracking and reminders.

Each scholarship gets an urgency level from its closing date and the student's
own tracking status (not started / preparing / documents ready / applied).
Reminders are created only for scholarships the student is tracking and has
not yet applied to.
"""
from models import scholarship_model, tracking_model, notification_model
from services.eligibility_service import days_until

STATUS_LABELS = {
    "not_started": "Not started",
    "preparing": "Preparing",
    "documents_ready": "Documents ready",
    "applied": "Applied",
}

URGENCY_META = {
    "closed": {"label": "Closed", "tone": "muted", "order": 4},
    "urgent": {"label": "Urgent", "tone": "danger", "order": 0},
    "soon":   {"label": "Closing soon", "tone": "warning", "order": 1},
    "later":  {"label": "Later", "tone": "success", "order": 2},
    "none":   {"label": "No deadline listed", "tone": "muted", "order": 3},
}

URGENT_DAYS = 7
SOON_DAYS = 30


def _urgency(days_left):
    if days_left is None:
        return "none"
    if days_left < 0:
        return "closed"
    if days_left <= URGENT_DAYS:
        return "urgent"
    if days_left <= SOON_DAYS:
        return "soon"
    return "later"


def build_deadlines(user_id):
    """Every active scholarship with its deadline urgency and tracking status.

    Sorted: open dated scholarships by nearest deadline, then those with no
    deadline, then closed ones (most recently closed first).
    """
    tracked = {t["scholarship_id"]: dict(t) for t in tracking_model.get_tracking(user_id)}
    items = []
    for row in scholarship_model.get_all_scholarships(active_only=True, exclude_sample=True) or []:
        s = dict(row)
        days = days_until(s.get("closes_on"))
        urgency = _urgency(days)
        meta = URGENCY_META[urgency]
        track = tracked.get(s["id"])
        status = track["status"] if track else "not_started"
        items.append({
            "scholarship": s,
            "days_left": days,
            "urgency": urgency,
            "urgency_label": meta["label"],
            "tone": meta["tone"],
            "is_tracked": track is not None,
            "status": status,
            "status_label": STATUS_LABELS.get(status, status),
            "notes": (track or {}).get("notes") or "",
            "is_applied": status == "applied",
        })

    def sort_key(i):
        days = i["days_left"]
        group = URGENCY_META[i["urgency"]]["order"]
        if i["urgency"] in ("urgent", "soon", "later"):
            return (0, days, i["scholarship"]["name"])
        if i["urgency"] == "none":
            return (1, 0, i["scholarship"]["name"])
        return (2, -days, i["scholarship"]["name"])      # closed: most recent first

    return sorted(items, key=sort_key)


def summary(items):
    """Counts for the page header and the dashboard."""
    open_items = [i for i in items if i["urgency"] != "closed"]
    return {
        "total": len(items),
        "urgent": sum(1 for i in items if i["urgency"] == "urgent" and not i["is_applied"]),
        "soon": sum(1 for i in items if i["urgency"] == "soon" and not i["is_applied"]),
        "open": len(open_items),
        "closed": len(items) - len(open_items),
        "applied": sum(1 for i in items if i["is_applied"]),
        "tracked": sum(1 for i in items if i["is_tracked"]),
    }


def upcoming(user_id, limit=3):
    """Next few open deadlines the student has not applied to (for the dashboard)."""
    items = [i for i in build_deadlines(user_id)
             if i["urgency"] in ("urgent", "soon", "later") and not i["is_applied"]]
    return items[:limit]


def set_tracking(user_id, scholarship_id, status, notes=None):
    """Save the student's tracking status. Returns True if saved, False if invalid."""
    if status not in tracking_model.STATUSES:
        return False
    if scholarship_model.get_scholarship(scholarship_id) is None:
        return False
    if notes is not None:
        notes = notes.strip()[:500] or None
    tracking_model.set_status(user_id, scholarship_id, status, notes)
    return True


def sync_notifications(user_id):
    """Create reminders for tracked scholarships closing within 7 days.

    Only scholarships the student is tracking (and has not applied to) get a
    reminder. The text is kept stable so the same reminder is not repeated.
    Returns the number of reminders checked.
    """
    count = 0
    for i in build_deadlines(user_id):
        if i["urgency"] != "urgent" or i["is_applied"] or not i["is_tracked"]:
            continue
        s = i["scholarship"]
        notification_model.add_notification(
            user_id,
            title=f"Deadline approaching: {s['name']}",
            message=f"Closes on {s['closes_on']}. Your status: {i['status_label']}.",
            kind="deadline",
            scholarship_id=s["id"],
        )
        count += 1
    return count