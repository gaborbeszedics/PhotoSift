"""Local auth v1 (ADR-0010): single admin user + session tokens, stdlib only.

Passwords are hashed with PBKDF2-HMAC-SHA256; sessions are opaque URL-safe
tokens stored with an expiry. No external identity provider in v1.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
import time
from pathlib import Path

from ..db import LockedConnection

_PBKDF2_ITERATIONS = 200_000
_SESSION_TTL_SECONDS = 7 * 24 * 3600  # one week
_MIN_PASSWORD_LENGTH = 8

_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    salt          TEXT NOT NULL,
    created_at    REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token      TEXT PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL
);
"""


def hash_password(password: str, salt: bytes) -> str:
    """PBKDF2-HMAC-SHA256 hex digest of ``password`` with the given salt."""
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _PBKDF2_ITERATIONS)
    return digest.hex()


class AuthStore:
    """User accounts and session tokens for the web UI (v1 local auth)."""

    def __init__(self, db_path: str | Path) -> None:
        self._conn = LockedConnection(db_path)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def has_users(self) -> bool:
        row = self._conn.execute("SELECT COUNT(*) AS n FROM users").fetchone()
        return int(row["n"]) > 0

    def setup(self, username: str, password: str) -> None:
        """Create the initial admin account. Fails when any user already exists."""
        if self.has_users():
            raise ValueError("setup already completed")
        self._validate_credentials(username, password)
        salt = secrets.token_bytes(16)
        self._conn.execute(
            "INSERT INTO users (username, password_hash, salt, created_at) VALUES (?, ?, ?, ?)",
            (username, hash_password(password, salt), salt.hex(), time.time()),
        )
        self._conn.commit()

    def login(self, username: str, password: str) -> str | None:
        """Verify credentials and return a new session token, or ``None``."""
        row = self._conn.execute(
            "SELECT user_id, password_hash, salt FROM users WHERE username = ?",
            (username,),
        ).fetchone()
        if row is None:
            # Constant-ish work factor even for unknown users.
            hash_password(password, b"0" * 16)
            return None
        expected = row["password_hash"]
        candidate = hash_password(password, bytes.fromhex(str(row["salt"])))
        if not hmac.compare_digest(candidate, str(expected)):
            return None
        token = secrets.token_urlsafe(32)
        now = time.time()
        self._conn.execute(
            "INSERT INTO sessions (token, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
            (token, row["user_id"], now, now + _SESSION_TTL_SECONDS),
        )
        self._conn.commit()
        return token

    def validate(self, token: str) -> bool:
        row = self._conn.execute(
            "SELECT expires_at FROM sessions WHERE token = ?", (token,)
        ).fetchone()
        return row is not None and float(row["expires_at"]) > time.time()

    def username_for(self, token: str) -> str | None:
        row = self._conn.execute(
            """
            SELECT u.username FROM sessions s
            JOIN users u ON u.user_id = s.user_id
            WHERE s.token = ? AND s.expires_at > ?
            """,
            (token, time.time()),
        ).fetchone()
        return str(row["username"]) if row is not None else None

    def logout(self, token: str) -> None:
        self._conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
        self._conn.commit()

    def cleanup_expired(self) -> int:
        """Delete expired sessions; returns the number removed."""
        cursor = self._conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (time.time(),))
        self._conn.commit()
        return cursor.rowcount

    @staticmethod
    def _validate_credentials(username: str, password: str) -> None:
        if not 2 <= len(username) <= 64:
            raise ValueError("username must be 2-64 characters")
        if len(password) < _MIN_PASSWORD_LENGTH:
            raise ValueError(f"password must be at least {_MIN_PASSWORD_LENGTH} characters")
