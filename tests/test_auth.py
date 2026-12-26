import tempfile
import sqlite3
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ease.auth import (
    AuthenticationError,
    AuthenticationRateLimitError,
    AuthService,
    hash_password,
    hash_session_token,
    normalize_username,
)
from ease.storage import ScenarioStore


class AuthServiceTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.store = ScenarioStore(Path(self.temporary_directory.name) / "ease.sqlite3")
        self.auth = AuthService(self.store)

    def tearDown(self):
        self.temporary_directory.cleanup()

    def test_password_hash_is_salted_and_verified(self):
        salt_a, hash_a = hash_password("StrongPassword#2026")
        salt_b, hash_b = hash_password("StrongPassword#2026")
        self.assertNotEqual(salt_a, salt_b)
        self.assertNotEqual(hash_a, hash_b)
        self.assertEqual(len(hash_a), 64)

        user = self.auth.create_user("security-admin", "StrongPassword#2026", "admin")
        self.assertIsNotNone(self.auth.authenticate("SECURITY-ADMIN", "StrongPassword#2026"))
        self.assertIsNone(self.auth.authenticate("security-admin", "IncorrectPassword#2026"))
        stored = self.store.get_user_by_username("security-admin")
        self.assertNotEqual(stored["password_hash"], b"StrongPassword#2026")

    def test_username_and_password_policies_are_enforced(self):
        for username in ("ab", "with spaces", "../admin", "x" * 33):
            with self.subTest(username=username), self.assertRaises(AuthenticationError):
                self.auth.create_user(username, "StrongPassword#2026", "analyst")
        with self.assertRaises(AuthenticationError):
            self.auth.create_user("short-password", "short", "analyst")
        with self.assertRaises(AuthenticationError):
            self.auth.create_user("invalid-role", "StrongPassword#2026", "owner")
        user = self.auth.create_user("valid-user", "StrongPassword#2026", "analyst")
        self.assertEqual(user["username"], "valid-user")

    def test_duplicate_usernames_are_case_insensitive(self):
        self.auth.create_user("same-user", "StrongPassword#2026", "analyst")
        with self.assertRaises(AuthenticationError):
            self.auth.create_user("SAME-USER", "AnotherStrong#2026", "viewer")

    def test_sessions_are_opaque_expiring_and_revocable(self):
        user = self.auth.create_user("session-user", "SessionPassword#2026", "analyst")
        token, csrf, expires_at = self.auth.create_session(user["id"])
        with sqlite3.connect(self.store.database_path) as connection:
            stored_hash = connection.execute(
                "SELECT token_hash FROM user_sessions WHERE user_id = ?",
                (user["id"],),
            ).fetchone()[0]
        self.assertEqual(stored_hash, hash_session_token(token))
        self.assertNotEqual(stored_hash, token)
        self.assertTrue(csrf)
        self.assertEqual(
            self.auth.get_session(token)["user"]["username"], "session-user",
        )
        self.auth.revoke_session(token)
        self.assertIsNone(self.auth.get_session(token))


    def test_expired_session_is_rejected(self):
        user = self.auth.create_user("expired-session", "ExpiredSession#2026", "analyst")
        token, _, _ = self.auth.create_session(user["id"])
        expired_at = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(timespec="seconds")
        with sqlite3.connect(self.store.database_path) as connection:
            connection.execute(
                "UPDATE user_sessions SET expires_at = ? WHERE user_id = ?",
                (expired_at, user["id"]),
            )
        self.assertIsNone(self.auth.get_session(token))

    def test_disabling_user_invalidates_existing_sessions(self):
        user = self.auth.create_user("disabled-user", "DisabledPassword#2026", "viewer")
        token, _, _ = self.auth.create_session(user["id"])
        updated = self.auth.update_user(user["id"], is_active=False)
        self.assertFalse(updated["is_active"])
        self.assertIsNone(self.auth.get_session(token))
        self.assertIsNone(self.auth.authenticate("disabled-user", "DisabledPassword#2026"))


    def test_role_change_invalidates_existing_sessions(self):
        user = self.auth.create_user("role-change", "RoleChangePassword#2026", "analyst")
        token, _, _ = self.auth.create_session(user["id"])
        updated = self.auth.update_user(user["id"], role="viewer")
        self.assertEqual(updated["role"], "viewer")
        self.assertIsNone(self.auth.get_session(token))

    def test_password_reset_invalidates_all_existing_sessions(self):
        user = self.auth.create_user("reset-user", "OriginalPassword#2026", "analyst")
        token, _, _ = self.auth.create_session(user["id"])
        self.auth.update_user(user["id"], password="NewPassword#Changed2026")
        self.assertIsNone(self.auth.get_session(token))
        self.assertIsNone(self.auth.authenticate("reset-user", "OriginalPassword#2026"))
        self.assertIsNotNone(self.auth.authenticate("reset-user", "NewPassword#Changed2026"))

    def test_last_active_administrator_cannot_be_demoted_or_disabled(self):
        admin = self.auth.create_user("sole-admin", "SoleAdminPassword#2026", "admin")
        with self.assertRaises(ValueError):
            self.auth.update_user(admin["id"], role="analyst")
        with self.assertRaises(ValueError):
            self.auth.update_user(admin["id"], is_active=False)
        self.assertEqual(self.store.get_user(admin["id"])["role"], "admin")

    def test_failed_login_attempts_are_rate_limited(self):
        self.auth.create_user("rate-limited", "RateLimitPassword#2026", "analyst")
        for _ in range(10):
            self.assertIsNone(
                self.auth.authenticate(
                    "rate-limited", "WrongPassword#2026", client_key="192.0.2.55",
                )
            )
        with self.assertRaises(AuthenticationRateLimitError):
            self.auth.authenticate(
                "rate-limited", "RateLimitPassword#2026", client_key="192.0.2.55",
            )
        self.assertIsNotNone(
            self.auth.authenticate(
                "rate-limited", "RateLimitPassword#2026", client_key="192.0.2.56",
            )
        )


if __name__ == "__main__":
    unittest.main()
