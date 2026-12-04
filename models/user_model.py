"""models/user_model.py - operations on the `users` table. Used by auth_routes.py."""
from werkzeug.security import generate_password_hash, check_password_hash
from database.db import query_db, execute_db


def create_user(full_name, email, password, is_admin=0):
    return execute_db(
        "INSERT INTO users (full_name, email, password_hash, is_admin) VALUES (?, ?, ?, ?)",
        (full_name.strip(), email.strip().lower(), generate_password_hash(password), is_admin),
    )


def get_user_by_id(user_id):
    return query_db("SELECT * FROM users WHERE id = ?", (user_id,), one=True)


def get_user_by_email(email):
    return query_db("SELECT * FROM users WHERE email = ?", (email.strip().lower(),), one=True)


def verify_login(email, password):
    """Return the user row if credentials are correct, else None."""
    user = get_user_by_email(email)
    if user and check_password_hash(user["password_hash"], password):
        return user
    return None


def update_password(user_id, new_password):
    execute_db("UPDATE users SET password_hash = ? WHERE id = ?",
               (generate_password_hash(new_password), user_id))


def delete_user(user_id):
    """Deletes the user; ON DELETE CASCADE removes profile, documents, tracking, notifications."""
    execute_db("DELETE FROM users WHERE id = ?", (user_id,))
