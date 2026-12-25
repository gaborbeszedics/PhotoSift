"""Tests for local auth (ADR-0010 v1)."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from spmanager.api.auth import AuthStore, hash_password


@pytest.fixture
def auth(tmp_path: Path):
    store = AuthStore(tmp_path / "auth.db")
    yield store
    store.close()


class TestPasswordHashing:
    def test_deterministic_with_same_salt(self):
        assert hash_password("password123", b"salt") == hash_password("password123", b"salt")

    def test_different_salts_differ(self):
        assert hash_password("password123", b"a") != hash_password("password123", b"b")


class TestSetup:
    def test_setup_creates_first_user(self, auth):
        auth.setup("admin", "longpassword1")
        assert auth.has_users() is True

    def test_setup_rejected_when_users_exist(self, auth):
        auth.setup("admin", "longpassword1")
        with pytest.raises(ValueError, match="already completed"):
            auth.setup("other", "longpassword2")

    def test_short_password_rejected(self, auth):
        with pytest.raises(ValueError, match="at least"):
            auth.setup("admin", "short")

    def test_short_username_rejected(self, auth):
        with pytest.raises(ValueError, match="username"):
            auth.setup("a", "longpassword1")


class TestLogin:
    def test_valid_credentials_return_token(self, auth):
        auth.setup("admin", "longpassword1")
        token = auth.login("admin", "longpassword1")
        assert token is not None
        assert auth.validate(token) is True

    def test_wrong_password_returns_none(self, auth):
        auth.setup("admin", "longpassword1")
        assert auth.login("admin", "wrongpassword") is None

    def test_unknown_user_returns_none(self, auth):
        auth.setup("admin", "longpassword1")
        assert auth.login("nobody", "longpassword1") is None


class TestSessions:
    def test_username_for_token(self, auth):
        auth.setup("admin", "longpassword1")
        token = auth.login("admin", "longpassword1")
        assert token is not None
        assert auth.username_for(token) == "admin"

    def test_logout_invalidates_token(self, auth):
        auth.setup("admin", "longpassword1")
        token = auth.login("admin", "longpassword1")
        assert token is not None
        auth.logout(token)
        assert auth.validate(token) is False

    def test_expired_session_rejected(self, auth):
        auth.setup("admin", "longpassword1")
        token = auth.login("admin", "longpassword1")
        assert token is not None
        # Force expiry by back-dating the session row.
        auth._conn.execute(  # noqa: SLF001 — test needs direct DB access
            "UPDATE sessions SET expires_at = ?", (time.time() - 1,)
        )
        auth._conn.commit()  # noqa: SLF001
        assert auth.validate(token) is False
        assert auth.username_for(token) is None

    def test_cleanup_expired_removes_rows(self, auth):
        auth.setup("admin", "longpassword1")
        token = auth.login("admin", "longpassword1")
        assert token is not None
        auth._conn.execute(  # noqa: SLF001
            "UPDATE sessions SET expires_at = ?", (time.time() - 1,)
        )
        auth._conn.commit()  # noqa: SLF001
        assert auth.cleanup_expired() == 1
