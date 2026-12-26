"""Password hashing and opaque-cookie session management for EASE."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import re
import secrets
import threading
import time
from typing import Any

from .storage import ScenarioStore

PASSWORD_MIN_LENGTH = 12
PASSWORD_MAX_LENGTH = 1024
SESSION_LIFETIME = timedelta(hours=12)
VALID_ROLES = {"admin", "analyst", "viewer"}
USERNAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._-]{2,31}$")
SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_LENGTH = 64
DUMMY_SALT = bytes.fromhex("8e0a2f5dcb7c4d91a7354e3b9b11c0a2")


class AuthenticationError(ValueError):
    """Raised when account credentials or account details are invalid."""


class AuthenticationRateLimitError(AuthenticationError):
    """Raised when an IP exceeds the failed-login attempt budget."""


def normalize_username(username: str) -> str:
    if not isinstance(username, str):
        raise AuthenticationError("Username must be text.")
    value = username.strip().lower()
    if not USERNAME_PATTERN.fullmatch(value):
        raise AuthenticationError(
            "Username must be 3 to 32 characters using letters, numbers, dot, underscore, or hyphen."
        )
    return value


def validate_password(password: str) -> None:
    if not isinstance(password, str):
        raise AuthenticationError("Password must be text.")
    if len(password) < PASSWORD_MIN_LENGTH:
        raise AuthenticationError(f"Password must contain at least {PASSWORD_MIN_LENGTH} characters.")
    if len(password) > PASSWORD_MAX_LENGTH:
        raise AuthenticationError(f"Password must not exceed {PASSWORD_MAX_LENGTH} characters.")


def hash_password(password: str, salt: bytes | None = None) -> tuple[bytes, bytes]:
    validate_password(password)
    actual_salt = salt or secrets.token_bytes(16)
    password_hash = hashlib.scrypt(
        password.encode("utf-8"),
        salt=actual_salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_LENGTH,
    )
    return actual_salt, password_hash


def hash_session_token(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _timestamp(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds")


class AuthService:
    """Account and session service backed by the EASE SQLite store."""

    def __init__(self, store: ScenarioStore) -> None:
        self.store = store
        self._attempt_lock = threading.Lock()
        self._failed_attempts: dict[str, tuple[float, int]] = {}
        self._attempt_window_seconds = 60.0
        self._maximum_failed_attempts = 10

    def _check_login_budget(self, client_key: str) -> None:
        now = time.monotonic()
        with self._attempt_lock:
            started, failures = self._failed_attempts.get(client_key, (now, 0))
            if now - started >= self._attempt_window_seconds:
                self._failed_attempts[client_key] = (now, 0)
                return
            if failures >= self._maximum_failed_attempts:
                raise AuthenticationRateLimitError(
                    "Too many failed sign-in attempts. Wait one minute before trying again."
                )

    def _record_login_result(self, client_key: str, *, success: bool) -> None:
        now = time.monotonic()
        with self._attempt_lock:
            if success:
                self._failed_attempts.pop(client_key, None)
                return
            started, failures = self._failed_attempts.get(client_key, (now, 0))
            if now - started >= self._attempt_window_seconds:
                started, failures = now, 0
            self._failed_attempts[client_key] = (started, failures + 1)
            if len(self._failed_attempts) > 1024:
                self._failed_attempts = {
                    key: value for key, value in self._failed_attempts.items()
                    if now - value[0] < self._attempt_window_seconds
                }

    def create_user(self, username: str, password: str, role: str = "analyst") -> dict[str, Any]:
        normalized_username = normalize_username(username)
        if role not in VALID_ROLES:
            raise AuthenticationError("Role must be admin, analyst, or viewer.")
        salt, password_hash = hash_password(password)
        try:
            return self.store.create_user(
                normalized_username, salt, password_hash, role,
            )
        except Exception as exc:
            if "UNIQUE constraint failed: users.username" in str(exc):
                raise AuthenticationError("That username already exists.") from exc
            raise

    def authenticate(
        self, username: str, password: str, *, client_key: str = "local",
    ) -> dict[str, Any] | None:
        self._check_login_budget(client_key)
        try:
            normalized_username = normalize_username(username)
        except AuthenticationError:
            normalized_username = ""
        if not isinstance(password, str) or len(password) > PASSWORD_MAX_LENGTH:
            password = ""
        row = self.store.get_user_by_username(normalized_username) if normalized_username else None
        salt = row["password_salt"] if row is not None else DUMMY_SALT
        expected = row["password_hash"] if row is not None else bytes(SCRYPT_LENGTH)
        candidate = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=SCRYPT_N,
            r=SCRYPT_R,
            p=SCRYPT_P,
            dklen=SCRYPT_LENGTH,
        )
        valid = hmac.compare_digest(candidate, expected)
        if row is None or not row["is_active"] or not valid:
            self._record_login_result(client_key, success=False)
            return None
        self._record_login_result(client_key, success=True)
        return {
            "id": row["id"],
            "username": row["username"],
            "role": row["role"],
            "is_active": True,
            "created_at": row["created_at"],
        }

    def create_session(self, user_id: int) -> tuple[str, str, str]:
        token = secrets.token_urlsafe(32)
        csrf_token = secrets.token_urlsafe(32)
        now = utc_now()
        expires = now + SESSION_LIFETIME
        self.store.delete_expired_sessions(_timestamp(now))
        self.store.create_session(
            hash_session_token(token), user_id, csrf_token,
            _timestamp(now), _timestamp(expires),
        )
        return token, csrf_token, _timestamp(expires)

    def get_session(self, token: str | None) -> dict[str, Any] | None:
        if not token or len(token) > 128:
            return None
        try:
            token_hash = hash_session_token(token)
        except UnicodeEncodeError:
            return None
        return self.store.get_session(token_hash, _timestamp(utc_now()))

    def revoke_session(self, token: str | None) -> None:
        if token and len(token) <= 128:
            try:
                self.store.delete_session(hash_session_token(token))
            except UnicodeEncodeError:
                pass

    def list_users(self) -> list[dict[str, Any]]:
        return self.store.list_users()

    def update_user(
        self, user_id: int, *, role: str | None = None,
        is_active: bool | None = None, password: str | None = None,
    ) -> dict[str, Any] | None:
        current = self.store.get_user(user_id)
        if current is None:
            return None
        new_role = current["role"] if role is None else role
        new_active = current["is_active"] if is_active is None else is_active
        if new_role not in VALID_ROLES:
            raise AuthenticationError("Role must be admin, analyst, or viewer.")
        if not isinstance(new_active, bool):
            raise AuthenticationError("is_active must be a boolean.")
        password_salt = None
        password_hash = None
        if password is not None:
            password_salt, password_hash = hash_password(password)
        return self.store.update_user(
            user_id, role=new_role, is_active=new_active,
            password_salt=password_salt, password_hash=password_hash,
        )
