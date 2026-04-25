"""
auth.py — User model and Flask-Login integration with SQLite backend.
"""
from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash
from .database import get_db


class User(UserMixin):
    """Minimal User model wrapping a SQLite row."""

    def __init__(self, id: int, username: str, role: str):
        self.id = id
        self.username = username
        self.role = role

    @staticmethod
    def get_by_id(user_id: int) -> "User | None":
        conn = get_db()
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        conn.close()
        if row:
            return User(row["id"], row["username"], row["role"])
        return None

    @staticmethod
    def get_by_username(username: str) -> "User | None":
        conn = get_db()
        row = conn.execute(
            "SELECT * FROM users WHERE username = ?", (username,)
        ).fetchone()
        conn.close()
        if row:
            return User(row["id"], row["username"], row["role"])
        return None

    @staticmethod
    def verify_password(username: str, password: str) -> "User | None":
        """Return User if credentials are valid, else None."""
        conn = get_db()
        row = conn.execute(
            "SELECT * FROM users WHERE username = ?", (username,)
        ).fetchone()
        conn.close()
        if row and check_password_hash(row["password"], password):
            return User(row["id"], row["username"], row["role"])
        return None

    @staticmethod
    def create(username: str, password: str, role: str = "user") -> bool:
        """Insert a new user. Returns False if username already exists."""
        try:
            conn = get_db()
            conn.execute(
                "INSERT INTO users (username, password, role) VALUES (?, ?, ?)",
                (username, generate_password_hash(password), role),
            )
            conn.commit()
            conn.close()
            return True
        except Exception:
            return False
