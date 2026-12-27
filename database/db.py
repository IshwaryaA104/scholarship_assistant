"""
database/db.py - SQLite connection helpers.
One connection per request is stored on Flask's `g` and closed automatically.
Every model file imports query_db / execute_db from here.
"""
import sqlite3
from flask import current_app, g


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row            # rows behave like dicts
        g.db.execute("PRAGMA foreign_keys = ON")   # enforce relationships
    return g.db


def close_db(e=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def query_db(sql, args=(), one=False):
    """SELECT helper. Always pass values via `args` (parameterised -> no SQL injection)."""
    cur = get_db().execute(sql, args)
    rows = cur.fetchall()
    cur.close()
    return (rows[0] if rows else None) if one else rows


def execute_db(sql, args=()):
    """INSERT/UPDATE/DELETE helper. Commits and returns the last row id."""
    db = get_db()
    cur = db.execute(sql, args)
    db.commit()
    last_id = cur.lastrowid
    cur.close()
    return last_id


def init_schema(db_path, schema_file):
    """Create all tables from schema.sql (used by init_db.py and tests)."""
    conn = sqlite3.connect(db_path)
    with open(schema_file, "r", encoding="utf-8") as f:
        conn.executescript(f.read())
    conn.commit()
    conn.close()


def init_app(app):
    app.teardown_appcontext(close_db)
