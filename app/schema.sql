PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;
PRAGMA busy_timeout = 5000;

CREATE TABLE IF NOT EXISTS tracks (
    track_id TEXT PRIMARY KEY,
    title_ar TEXT NOT NULL,
    lessons_count INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'PLANNED'
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    password_salt TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    revoked_at TEXT,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS lesson_completions (
    user_id INTEGER NOT NULL,
    lesson_id INTEGER NOT NULL CHECK (lesson_id >= 1 AND lesson_id <= 20),
    xp_awarded INTEGER NOT NULL DEFAULT 25,
    score INTEGER,
    completed_at TEXT NOT NULL,
    PRIMARY KEY (user_id, lesson_id),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS arcade_completions (
    user_id INTEGER NOT NULL,
    game_id TEXT NOT NULL,
    xp_awarded INTEGER NOT NULL,
    badge_key TEXT NOT NULL,
    completed_at TEXT NOT NULL,
    PRIMARY KEY (user_id, game_id),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS user_prefs (
    user_id INTEGER PRIMARY KEY,
    student_name TEXT NOT NULL DEFAULT '',
    dark_mode INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    event_type TEXT NOT NULL,
    detail TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS course_progress (
    user_id INTEGER NOT NULL,
    track_id TEXT NOT NULL,
    lesson_id TEXT NOT NULL,
    best_score INTEGER NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (user_id, track_id, lesson_id),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS course_results (
    user_id INTEGER NOT NULL,
    track_id TEXT NOT NULL,
    lesson_id TEXT NOT NULL,
    revision TEXT NOT NULL,
    best_score INTEGER NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (user_id, track_id, lesson_id, revision),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS assessment_attempts (
    attempt_id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    track_id TEXT NOT NULL,
    lesson_id TEXT NOT NULL,
    revision TEXT NOT NULL,
    layout TEXT NOT NULL,
    started_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    submitted_at REAL,
    score INTEGER,
    passed INTEGER,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_attempts_user ON assessment_attempts (user_id, track_id, lesson_id);

CREATE TABLE IF NOT EXISTS user_access (
    user_id INTEGER PRIMARY KEY,
    role TEXT NOT NULL CHECK (role IN ('student','teacher','admin')),
    status TEXT NOT NULL CHECK (status IN ('pending','active','suspended')),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS invites (
    code_hash TEXT PRIMARY KEY,
    role TEXT NOT NULL,
    uses_left INTEGER NOT NULL,
    expires_at TEXT NOT NULL,
    created_by INTEGER NOT NULL
);
