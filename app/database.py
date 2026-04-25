"""
database.py — SQLite database initialisation and connection management.
"""
import logging
import os
import sqlite3
from werkzeug.security import generate_password_hash


DATABASE_PATH = os.getenv("DATABASE_PATH", "./database.db")
logger = logging.getLogger(__name__)


def get_db() -> sqlite3.Connection:
    """Return a new SQLite connection with row factory."""
    db_path = os.path.abspath(DATABASE_PATH)
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    """
    Create tables and seed/update the admin user safely.

    This function is idempotent and tolerant to concurrent startup of
    multiple Gunicorn workers.
    """
    conn = get_db()
    cursor = conn.cursor()

    try:
        cursor.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                username    TEXT    NOT NULL UNIQUE,
                password    TEXT    NOT NULL,
                role        TEXT    NOT NULL DEFAULT 'user',
                created_at  TEXT    NOT NULL DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS extractions (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id         INTEGER NOT NULL,
                filename        TEXT    NOT NULL,
                stored_filename TEXT,
                status          TEXT    NOT NULL DEFAULT 'pending',
                pages           INTEGER DEFAULT 0,
                method          TEXT,
                result_json     TEXT,
                created_at      TEXT    NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (user_id) REFERENCES users(id)
            );
        """)

        # Non-destructive migration: add stored_filename if upgrading from older schema
        cols = [r[1] for r in cursor.execute("PRAGMA table_info(extractions)").fetchall()]
        if "stored_filename" not in cols:
            cursor.execute("ALTER TABLE extractions ADD COLUMN stored_filename TEXT")

        admin_username = os.getenv("ADMIN_USERNAME", "admin")
        admin_password = os.getenv("ADMIN_PASSWORD", "")
        flask_env = os.getenv("FLASK_ENV", "production")

        # Dev fallback only if the admin user does not already exist
        if not admin_password and flask_env == "development":
            admin_password = "admin1234"
            logger.warning(
                "[DB][DEV] Default admin credentials enabled -> username: %s / password: admin1234",
                admin_username,
            )
            logger.warning("[DB][DEV] Change this before going to production!")

        # Check whether admin already exists
        existing_admin = cursor.execute(
            "SELECT id FROM users WHERE username = ?",
            (admin_username,),
        ).fetchone()

        if existing_admin is None:
            if not admin_password:
                # Only block startup if there are no users at all and no way to create the first admin
                user_count = cursor.execute("SELECT COUNT(*) FROM users").fetchone()[0]
                if user_count == 0:
                    raise RuntimeError(
                        "No users in database and ADMIN_PASSWORD env var is not set. "
                        "Set ADMIN_PASSWORD to create the initial admin account."
                    )

                logger.info(
                    "[DB] Admin user '%s' does not exist, but other users already exist. "
                    "Skipping admin creation because ADMIN_PASSWORD is not set.",
                    admin_username,
                )
            else:
                try:
                    cursor.execute(
                        "INSERT INTO users (username, password, role) VALUES (?, ?, ?)",
                        (admin_username, generate_password_hash(admin_password), "admin"),
                    )
                    logger.info("[DB] Admin user '%s' created.", admin_username)
                except sqlite3.IntegrityError:
                    # Another worker may have inserted the same admin concurrently
                    logger.info(
                        "[DB] Admin user '%s' was created concurrently by another worker.",
                        admin_username,
                    )
        else:
            logger.info("[DB] Admin user '%s' already exists. Skipping creation.", admin_username)

        conn.commit()

    finally:
        conn.close()