-- schema.sql : SQLite schema for the Scholarship Eligibility & Readiness Assistant
-- Run by init_db.py. Safe to re-run: tables are dropped and recreated there.

PRAGMA foreign_keys = ON;

-- 1. Accounts -------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name     TEXT    NOT NULL,
    email         TEXT    NOT NULL UNIQUE,
    password_hash TEXT    NOT NULL,                 -- never store plain passwords
    is_admin      INTEGER NOT NULL DEFAULT 0 CHECK (is_admin IN (0,1)),
    created_at    TEXT    NOT NULL DEFAULT (datetime('now'))
);

-- 2. Student profile (one row per user) ----------------------------------
CREATE TABLE IF NOT EXISTS student_profiles (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
    gender          TEXT,                            -- Male / Female / Other / Prefer not to say
    course          TEXT,                            -- e.g. B.E., B.Tech, B.Sc
    department      TEXT,                            -- e.g. Computer Science
    year_of_study   INTEGER CHECK (year_of_study BETWEEN 1 AND 6),
    college_type    TEXT,                            -- Government / Aided / Private / Autonomous
    cgpa            REAL    CHECK (cgpa BETWEEN 0 AND 10),
    annual_income   INTEGER CHECK (annual_income >= 0),   -- family income in INR (optional)
    category        TEXT,                            -- General / OBC / BC / MBC / SC / ST (optional)
    state           TEXT,
    is_disabled     INTEGER CHECK (is_disabled IN (0,1)),
    first_graduate  INTEGER CHECK (first_graduate IN (0,1)),
    consent_given   INTEGER NOT NULL DEFAULT 0,      -- student agreed to data use
    updated_at      TEXT    NOT NULL DEFAULT (datetime('now'))
);

-- 3. Scholarships (editable data, not hard-coded) -------------------------
CREATE TABLE IF NOT EXISTS scholarships (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT    NOT NULL,
    provider      TEXT    NOT NULL,
    provider_type TEXT,                              -- Government / Private / Institution
    description   TEXT,
    amount        INTEGER,                           -- INR per year (nullable)
    opens_on      TEXT,                              -- ISO date YYYY-MM-DD
    closes_on     TEXT,                              -- ISO date YYYY-MM-DD
    official_url  TEXT,
    is_sample     INTEGER NOT NULL DEFAULT 1,        -- 1 = SAMPLE data, not official
    is_verified   INTEGER NOT NULL DEFAULT 0,        -- set 1 only after checking an official source
    source_note   TEXT,                              -- where the data came from
    is_active     INTEGER NOT NULL DEFAULT 1,
    created_at    TEXT    NOT NULL DEFAULT (datetime('now'))
);

-- 4. Eligibility rules stored as rows -------------------------------------
-- field    : cgpa | annual_income | category | state | year_of_study | course |
--            college_type | gender | is_disabled | first_graduate
-- operator : eq | in | gte | lte | gt | lt | is_true
-- value    : text; for 'in' use comma separated list e.g. "SC,ST,OBC"
CREATE TABLE IF NOT EXISTS eligibility_criteria (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    scholarship_id INTEGER NOT NULL REFERENCES scholarships(id) ON DELETE CASCADE,
    field          TEXT    NOT NULL,
    operator       TEXT    NOT NULL CHECK (operator IN ('eq','in','gte','lte','gt','lt','is_true')),
    value          TEXT,
    is_mandatory   INTEGER NOT NULL DEFAULT 1 CHECK (is_mandatory IN (0,1)),
    description    TEXT    NOT NULL                  -- human-readable rule shown to students
);

-- 5. Master list of document types ----------------------------------------
CREATE TABLE IF NOT EXISTS document_types (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    code        TEXT NOT NULL UNIQUE,
    name        TEXT NOT NULL,
    description TEXT,
    how_to_get  TEXT                                 -- short guidance shown in action plan
);

-- 6. Which documents each scholarship needs -------------------------------
CREATE TABLE IF NOT EXISTS scholarship_documents (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    scholarship_id   INTEGER NOT NULL REFERENCES scholarships(id) ON DELETE CASCADE,
    document_type_id INTEGER NOT NULL REFERENCES document_types(id) ON DELETE CASCADE,
    is_mandatory     INTEGER NOT NULL DEFAULT 1 CHECK (is_mandatory IN (0,1)),
    UNIQUE (scholarship_id, document_type_id)
);

-- 7. Student's document status (one row per student per document type) ----
CREATE TABLE IF NOT EXISTS student_documents (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id           INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    document_type_id  INTEGER NOT NULL REFERENCES document_types(id) ON DELETE CASCADE,
    status            TEXT    NOT NULL DEFAULT 'missing' CHECK (status IN ('available','missing')),
    stored_filename   TEXT,                          -- random name of uploaded file (optional)
    original_filename TEXT,
    updated_at        TEXT    NOT NULL DEFAULT (datetime('now')),
    UNIQUE (user_id, document_type_id)
);

-- 8. Cached recommendation results ----------------------------------------
CREATE TABLE IF NOT EXISTS scholarship_recommendations (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id            INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    scholarship_id     INTEGER NOT NULL REFERENCES scholarships(id) ON DELETE CASCADE,
    match_score        REAL    NOT NULL,             -- 0-100 similarity/fit score
    eligibility_status TEXT    NOT NULL,             -- eligible | partially_eligible | not_eligible
    reasons            TEXT,                         -- JSON list of matching reasons
    generated_at       TEXT    NOT NULL DEFAULT (datetime('now')),
    UNIQUE (user_id, scholarship_id)
);

-- 9. Application preparation tracking -------------------------------------
CREATE TABLE IF NOT EXISTS application_tracking (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id        INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    scholarship_id INTEGER NOT NULL REFERENCES scholarships(id) ON DELETE CASCADE,
    status         TEXT    NOT NULL DEFAULT 'not_started'
                   CHECK (status IN ('not_started','preparing','documents_ready','applied')),
    notes          TEXT,
    updated_at     TEXT    NOT NULL DEFAULT (datetime('now')),
    UNIQUE (user_id, scholarship_id)
);

-- 10. Dashboard reminders -------------------------------------------------
CREATE TABLE IF NOT EXISTS notifications (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id        INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    scholarship_id INTEGER REFERENCES scholarships(id) ON DELETE SET NULL,
    title          TEXT    NOT NULL,
    message        TEXT    NOT NULL,
    kind           TEXT    NOT NULL DEFAULT 'info',  -- info | deadline | document
    is_read        INTEGER NOT NULL DEFAULT 0 CHECK (is_read IN (0,1)),
    created_at     TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_criteria_scholarship ON eligibility_criteria(scholarship_id);
CREATE INDEX IF NOT EXISTS idx_sch_docs_scholarship ON scholarship_documents(scholarship_id);
CREATE INDEX IF NOT EXISTS idx_student_docs_user     ON student_documents(user_id);
CREATE INDEX IF NOT EXISTS idx_notifications_user    ON notifications(user_id, is_read);
