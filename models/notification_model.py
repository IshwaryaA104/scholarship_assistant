"""models/notification_model.py - dashboard reminders. Filled by notification_service (Phase 4)."""
from database.db import query_db, execute_db


def add_notification(user_id, title, message, kind="info", scholarship_id=None):
    # avoid duplicate unread reminders with identical text
    existing = query_db(
        "SELECT id FROM notifications WHERE user_id=? AND title=? AND message=? AND is_read=0",
        (user_id, title, message), one=True)
    if existing:
        return existing["id"]
    return execute_db(
        "INSERT INTO notifications (user_id, scholarship_id, title, message, kind) VALUES (?, ?, ?, ?, ?)",
        (user_id, scholarship_id, title, message, kind))


def get_unread(user_id, limit=10):
    return query_db(
        "SELECT * FROM notifications WHERE user_id = ? AND is_read = 0 ORDER BY created_at DESC LIMIT ?",
        (user_id, limit))


def mark_all_read(user_id):
    execute_db("UPDATE notifications SET is_read = 1 WHERE user_id = ?", (user_id,))
