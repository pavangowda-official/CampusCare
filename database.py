import sqlite3
from datetime import datetime, timezone
from typing import Optional

from flask import current_app, g
from flask_login import LoginManager
from flask_wtf.csrf import CSRFProtect

login_manager = LoginManager()
csrf = CSRFProtect()

login_manager.login_view = "auth.login"
login_manager.login_message = "Please sign in to access CampusCare."
login_manager.login_message_category = "warning"


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def dt_to_str(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def str_to_dt(val: Optional[str]) -> Optional[datetime]:
    if not val:
        return None
    if isinstance(val, datetime):
        return val
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(val, fmt)
        except ValueError:
            continue
    return None


def _connect(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path, timeout=15.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    if db_path != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL")
    return conn


def get_db() -> sqlite3.Connection:
    """Return the active SQLite connection for the current request or test app."""
    mem_conn = current_app.extensions.get("campuscare_memory_db")
    if mem_conn is not None:
        return mem_conn

    if "_sqlite_db" not in g:
        db_path = current_app.config["DATABASE_PATH"]
        g._sqlite_db = _connect(db_path)
    return g._sqlite_db


def close_db(e=None) -> None:
    conn = g.pop("_sqlite_db", None)
    if conn is not None:
        conn.close()


def init_db(app) -> None:
    db_path = app.config["DATABASE_PATH"]
    if db_path == ":memory:":
        conn = _connect(":memory:")
        app.extensions["campuscare_memory_db"] = conn
    else:
        conn = _connect(db_path)

    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'student',
            department_or_course TEXT NOT NULL DEFAULT 'Computer Science',
            campus_id_number TEXT,
            phone TEXT,
            is_active_account INTEGER NOT NULL DEFAULT 1,
            auth_provider TEXT NOT NULL DEFAULT 'local',
            google_sub TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_users_email ON users(email);
        CREATE INDEX IF NOT EXISTS idx_users_role ON users(role);

        CREATE TABLE IF NOT EXISTS departments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            code TEXT NOT NULL UNIQUE,
            head_name TEXT NOT NULL,
            contact_email TEXT NOT NULL,
            sla_hours INTEGER NOT NULL DEFAULT 24,
            description TEXT,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS complaints (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ticket_code TEXT NOT NULL UNIQUE,
            user_id INTEGER NOT NULL,
            department_id INTEGER,
            assigned_faculty_id INTEGER,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            category TEXT NOT NULL,
            location TEXT NOT NULL,
            priority TEXT NOT NULL DEFAULT 'Medium',
            status TEXT NOT NULL DEFAULT 'Pending',
            image_filename TEXT,
            resolution_remarks TEXT,
            ai_suggested_category TEXT,
            ai_suggested_priority TEXT,
            duplicate_of_id INTEGER,
            feedback_rating INTEGER,
            feedback_comment TEXT,
            feedback_at TEXT,
            reopen_count INTEGER NOT NULL DEFAULT 0,
            escalated_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            resolved_at TEXT,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (department_id) REFERENCES departments(id) ON DELETE SET NULL,
            FOREIGN KEY (assigned_faculty_id) REFERENCES users(id) ON DELETE SET NULL,
            FOREIGN KEY (duplicate_of_id) REFERENCES complaints(id) ON DELETE SET NULL
        );
        CREATE INDEX IF NOT EXISTS idx_complaints_user ON complaints(user_id);
        CREATE INDEX IF NOT EXISTS idx_complaints_status ON complaints(status);
        CREATE INDEX IF NOT EXISTS idx_complaints_category ON complaints(category);
        CREATE INDEX IF NOT EXISTS idx_complaints_created ON complaints(created_at);

        CREATE TABLE IF NOT EXISTS complaint_status_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            complaint_id INTEGER NOT NULL,
            old_status TEXT,
            new_status TEXT NOT NULL,
            changed_by_id INTEGER,
            remarks TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY (complaint_id) REFERENCES complaints(id) ON DELETE CASCADE,
            FOREIGN KEY (changed_by_id) REFERENCES users(id) ON DELETE SET NULL
        );
        CREATE INDEX IF NOT EXISTS idx_history_complaint ON complaint_status_history(complaint_id);

        CREATE TABLE IF NOT EXISTS notifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            complaint_id INTEGER,
            title TEXT NOT NULL,
            message TEXT NOT NULL,
            notif_type TEXT NOT NULL DEFAULT 'info',
            is_read INTEGER NOT NULL DEFAULT 0,
            event_key TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (complaint_id) REFERENCES complaints(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_notif_user ON notifications(user_id, is_read);

        CREATE TABLE IF NOT EXISTS chat_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            sender TEXT NOT NULL,
            message TEXT NOT NULL,
            mode TEXT NOT NULL DEFAULT 'fallback',
            suggested_category TEXT,
            suggested_priority TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_chat_user ON chat_messages(user_id, id);

        CREATE TABLE IF NOT EXISTS audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            actor_id INTEGER,
            action TEXT NOT NULL,
            target_type TEXT,
            target_id INTEGER,
            details TEXT,
            ip_address TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY (actor_id) REFERENCES users(id) ON DELETE SET NULL
        );
        CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_logs(created_at DESC);
        """
    )

    # Safe schema migration for existing SQLite databases without losing records
    cols = {row["name"] for row in conn.execute("PRAGMA table_info(complaints)").fetchall()}
    migrations = {
        "assigned_faculty_id": "INTEGER REFERENCES users(id) ON DELETE SET NULL",
        "feedback_rating": "INTEGER",
        "feedback_comment": "TEXT",
        "feedback_at": "TEXT",
        "reopen_count": "INTEGER NOT NULL DEFAULT 0",
        "escalated_at": "TEXT",
    }
    for col_name, col_def in migrations.items():
        if col_name not in cols:
            conn.execute(f"ALTER TABLE complaints ADD COLUMN {col_name} {col_def}")

    notif_cols = {row["name"] for row in conn.execute("PRAGMA table_info(notifications)").fetchall()}
    if "event_key" not in notif_cols:
        conn.execute("ALTER TABLE notifications ADD COLUMN event_key TEXT")

    user_cols = {row["name"] for row in conn.execute("PRAGMA table_info(users)").fetchall()}
    if "auth_provider" not in user_cols:
        conn.execute("ALTER TABLE users ADD COLUMN auth_provider TEXT NOT NULL DEFAULT 'local'")
    if "google_sub" not in user_cols:
        conn.execute("ALTER TABLE users ADD COLUMN google_sub TEXT")

    conn.commit()
    if db_path != ":memory:":
        conn.close()

    app.teardown_appcontext(close_db)


def backup_database(dest_path: str) -> None:
    """Create a safe online SQLite backup copy."""
    src_conn = get_db()
    dst_conn = sqlite3.connect(dest_path)
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
