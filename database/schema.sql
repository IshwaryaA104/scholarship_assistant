-- schema.sql : SQLite schema (v2) for the Scholarship Eligibility & Readiness Assistant
-- Includes verified NSP scholarship fields, document verification workflow, and
-- status-only Aadhaar verification tracking (no Aadhaar numbers or OTPs stored).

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

-- 3. Scholarships (verified official records, editable via Admin) ---------
CREATE TABLE IF NOT EXISTS scholarships (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    name                TEXT    NOT NULL,
    provider            TEXT    NOT NULL,
    provider_type       TEXT,                        -- Government / State / Private / Institution
    description         TEXT,
    amount              INTEGER,                     -- INR per year (nullable)
    opens_on            TEXT,                        -- ISO date YYYY-MM-DD (nullable)
    closes_on           TEXT,                        -- ISO date YYYY-MM-DD (nullable)
    official_url        TEXT,                        -- official scheme/portal page
    application_url     TEXT,                        -- official page where students apply
    source_url          TEXT,                        -- official page details were verified from
    last_verified_on    TEXT,                        -- ISO date YYYY-MM-DD set by admin
    verified_by         INTEGER REFERENCES users(id) ON DELETE SET NULL,
    application_status  TEXT    NOT NULL DEFAULT 'unknown'
                        CHECK (application_status IN ('open','upcoming','closed','unknown')),
    eligibility_summary TEXT,                        -- official eligibility summary text
    documents_note      TEXT,                        -- official note about required documents
    is_sample           INTEGER NOT NULL DEFAULT 0 CHECK (is_sample IN (0,1)),
    is_verified         INTEGER NOT NULL DEFAULT 0 CHECK (is_verified IN (0,1)),
    source_note         TEXT,                        -- provenance / verification note
    is_active           INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1)),
    created_at          TEXT    NOT NULL DEFAULT (datetime('now'))
);

-- 4. Eligibility rules stored as rows -------------------------------------
CREATE TABLE IF NOT EXISTS eligibility_criteria (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    scholarship_id INTEGER NOT NULL REFERENCES scholarships(id) ON DELETE CASCADE,
    field          TEXT    NOT NULL,
    operator       TEXT    NOT NULL CHECK (operator IN ('eq','ne','in','not_in','gte','lte','gt','lt','between','is_true','is_false')),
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

-- 7. Student documents & verification status ------------------------------
CREATE TABLE IF NOT EXISTS student_documents (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id             INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    document_type_id    INTEGER NOT NULL REFERENCES document_types(id) ON DELETE CASCADE,
    -- missing   : nothing uploaded
    -- available : legacy self-marked status (NOT verified)
    -- pending   : uploaded, waiting for admin or issuer verification
    -- verified  : confirmed by an admin or authorized issuer API (never OCR alone)
    -- rejected  : see rejection_reason; student may re-upload
    status              TEXT    NOT NULL DEFAULT 'missing'
                        CHECK (status IN ('missing','available','pending','verified','rejected')),
    stored_filename     TEXT,                        -- random UUID filename inside /uploads
    original_filename   TEXT,                        -- sanitised display name
    mime_type           TEXT,
    file_sha256         TEXT,
    uploaded_at         TEXT,
    verification_source TEXT
                        CHECK (verification_source IN ('ocr_check','admin','issuer_api')
                               OR verification_source IS NULL),
    rejection_reason    TEXT,
    ocr_findings        TEXT,                        -- JSON flags only (no raw identity text)
    reviewed_by         INTEGER REFERENCES users(id) ON DELETE SET NULL,
    reviewed_at         TEXT,
    updated_at          TEXT    NOT NULL DEFAULT (datetime('now')),
    UNIQUE (user_id, document_type_id)
);

-- 8. Aadhaar verification status ONLY (NO Aadhaar numbers, NO OTPs) -------
CREATE TABLE IF NOT EXISTS aadhaar_verifications (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id            INTEGER NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
    status             TEXT    NOT NULL DEFAULT 'not_started'
                       CHECK (status IN ('not_started','pending_provider','verified','failed')),
    provider_name      TEXT,                         -- set only when an authorized provider is connected
    provider_reference TEXT,                         -- provider transaction reference only
    updated_at         TEXT    NOT NULL DEFAULT (datetime('now'))
);

-- 9. Cached recommendation results ----------------------------------------
CREATE TABLE IF NOT EXISTS scholarship_recommendations (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id            INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    scholarship_id     INTEGER NOT NULL REFERENCES scholarships(id) ON DELETE CASCADE,
    match_score        REAL    NOT NULL,
    eligibility_status TEXT    NOT NULL,
    reasons            TEXT,                         -- JSON list of matching reasons
    generated_at       TEXT    NOT NULL DEFAULT (datetime('now')),
    UNIQUE (user_id, scholarship_id)
);

-- 10. Application preparation tracking ------------------------------------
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

-- 11. Dashboard reminders -------------------------------------------------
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
CREATE INDEX IF NOT EXISTS idx_student_docs_user    ON student_documents(user_id);
CREATE INDEX IF NOT EXISTS idx_student_docs_status  ON student_documents(user_id, status);
CREATE INDEX IF NOT EXISTS idx_notifications_user   ON notifications(user_id, is_read);
