"""SQLite-backed persistence for named EASE policy scenarios."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Any, Iterator, Mapping

MAX_NAME_LENGTH = 80
MAX_NOTES_LENGTH = 500
MAX_PAGE_SIZE = 100
SUPPORTED_SCHEMA_VERSION = 2


class ScenarioStore:
    """Small transactional scenario library using only the Python standard library."""

    def __init__(self, database_path: str | Path) -> None:
        self.database_path = Path(database_path).expanduser().resolve()
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(str(self.database_path), timeout=5.0)
        connection.row_factory = sqlite3.Row
        try:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA busy_timeout = 5000")
            with connection:
                yield connection
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            if version > SUPPORTED_SCHEMA_VERSION:
                raise RuntimeError(
                    f"Database schema version {version} is newer than this EASE application supports."
                )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    password_salt BLOB NOT NULL,
                    password_hash BLOB NOT NULL,
                    role TEXT NOT NULL CHECK(role IN ('admin', 'analyst', 'viewer')),
                    is_active INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0, 1)),
                    created_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS user_sessions (
                    token_hash TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    csrf_token TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_user_sessions_expiry "
                "ON user_sessions(expires_at)"
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS saved_scenarios (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL CHECK(length(name) BETWEEN 1 AND 80),
                    notes TEXT NOT NULL DEFAULT '' CHECK(length(notes) <= 500),
                    scenario_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    owner_user_id INTEGER REFERENCES users(id)
                )
                """
            )
            scenario_columns = {
                row["name"] for row in connection.execute("PRAGMA table_info(saved_scenarios)")
            }
            if "owner_user_id" not in scenario_columns:
                connection.execute(
                    "ALTER TABLE saved_scenarios ADD COLUMN owner_user_id "
                    "INTEGER REFERENCES users(id)"
                )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_saved_scenarios_updated "
                "ON saved_scenarios(updated_at DESC, id DESC)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_saved_scenarios_owner_updated "
                "ON saved_scenarios(owner_user_id, updated_at DESC, id DESC)"
            )
            connection.execute("PRAGMA user_version = 2")

    @staticmethod
    def _validate_details(name: str, notes: str) -> tuple[str, str]:
        if not isinstance(name, str):
            raise ValueError("Scenario name must be text.")
        normalized_name = name.strip()
        if not normalized_name or len(normalized_name) > MAX_NAME_LENGTH:
            raise ValueError(f"Scenario name must contain 1 to {MAX_NAME_LENGTH} characters.")
        if not isinstance(notes, str):
            raise ValueError("Scenario notes must be text.")
        normalized_notes = notes.strip()
        if len(normalized_notes) > MAX_NOTES_LENGTH:
            raise ValueError(f"Scenario notes must not exceed {MAX_NOTES_LENGTH} characters.")
        return normalized_name, normalized_notes

    @staticmethod
    def _serialize_scenario(scenario: Mapping[str, Any]) -> str:
        if not isinstance(scenario, Mapping):
            raise ValueError("Scenario must be a JSON object.")
        try:
            return json.dumps(
                dict(scenario), ensure_ascii=False, sort_keys=True,
                allow_nan=False, separators=(",", ":"),
            )
        except (TypeError, ValueError) as exc:
            raise ValueError("Scenario contains values that cannot be stored as JSON.") from exc

    @staticmethod
    def _to_record(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "name": row["name"],
            "notes": row["notes"],
            "scenario": json.loads(row["scenario_json"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }


    def health_check(self) -> dict[str, int | str]:
        """Check that the configured database is readable and the schema is supported."""
        with self._connect() as connection:
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            connection.execute("SELECT COUNT(*) FROM saved_scenarios").fetchone()
            connection.execute("SELECT COUNT(*) FROM users").fetchone()
            connection.execute("SELECT COUNT(*) FROM user_sessions").fetchone()
        if version != SUPPORTED_SCHEMA_VERSION:
            raise RuntimeError(f"Unsupported scenario database schema version: {version}.")
        return {"status": "ok", "schema_version": version}

    def create(
        self, name: str, notes: str, scenario: Mapping[str, Any],
        *, owner_user_id: int,
    ) -> dict[str, Any]:
        name, notes = self._validate_details(name, notes)
        scenario_json = self._serialize_scenario(scenario)
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO saved_scenarios(
                    name, notes, scenario_json, created_at, updated_at, owner_user_id
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (name, notes, scenario_json, now, now, owner_user_id),
            )
            row = connection.execute(
                "SELECT * FROM saved_scenarios WHERE id = ?", (cursor.lastrowid,)
            ).fetchone()
        return self._to_record(row)

    def update(
        self, scenario_id: int, name: str, notes: str,
        scenario: Mapping[str, Any], *, owner_user_id: int,
        include_all: bool = False,
    ) -> dict[str, Any] | None:
        name, notes = self._validate_details(name, notes)
        scenario_json = self._serialize_scenario(scenario)
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        scope = "" if include_all else " AND owner_user_id = ?"
        parameters: tuple[Any, ...] = (
            (name, notes, scenario_json, now, scenario_id)
            if include_all else
            (name, notes, scenario_json, now, scenario_id, owner_user_id)
        )
        with self._connect() as connection:
            cursor = connection.execute(
                f"""
                UPDATE saved_scenarios
                SET name = ?, notes = ?, scenario_json = ?, updated_at = ?
                WHERE id = ?{scope}
                """,
                parameters,
            )
            if cursor.rowcount == 0:
                return None
            row = connection.execute(
                "SELECT * FROM saved_scenarios WHERE id = ?", (scenario_id,)
            ).fetchone()
        return self._to_record(row)

    def get(
        self, scenario_id: int, *, owner_user_id: int, include_all: bool = False,
    ) -> dict[str, Any] | None:
        scope = "" if include_all else " AND owner_user_id = ?"
        parameters: tuple[Any, ...] = (scenario_id,) if include_all else (scenario_id, owner_user_id)
        with self._connect() as connection:
            row = connection.execute(
                f"SELECT * FROM saved_scenarios WHERE id = ?{scope}", parameters
            ).fetchone()
        return self._to_record(row) if row is not None else None

    def list(
        self, *, owner_user_id: int, include_all: bool = False,
        query: str = "", limit: int = 25, offset: int = 0,
    ) -> dict[str, Any]:
        if not isinstance(query, str) or len(query) > 100:
            raise ValueError("Search query must be text with at most 100 characters.")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_PAGE_SIZE:
            raise ValueError(f"Page size must be between 1 and {MAX_PAGE_SIZE}.")
        if isinstance(offset, bool) or not isinstance(offset, int) or not 0 <= offset <= 1_000_000:
            raise ValueError("Page offset must be between 0 and 1,000,000.")

        search = query.strip()
        clauses: list[str] = []
        parameters: tuple[Any, ...] = ()
        if not include_all:
            clauses.append("owner_user_id = ?")
            parameters = (owner_user_id,)
        if search:
            escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            clauses.append("name LIKE ? ESCAPE '\\'")
            parameters += (f"%{escaped}%",)
        where = "WHERE " + " AND ".join(clauses) if clauses else ""

        with self._connect() as connection:
            total = connection.execute(
                f"SELECT COUNT(*) FROM saved_scenarios {where}", parameters
            ).fetchone()[0]
            rows = connection.execute(
                f"""
                SELECT * FROM saved_scenarios
                {where}
                ORDER BY updated_at DESC, id DESC
                LIMIT ? OFFSET ?
                """,
                (*parameters, limit, offset),
            ).fetchall()
        return {
            "items": [self._to_record(row) for row in rows],
            "total": total,
            "limit": limit,
            "offset": offset,
            "query": search,
        }

    def delete(
        self, scenario_id: int, *, owner_user_id: int, include_all: bool = False,
    ) -> bool:
        scope = "" if include_all else " AND owner_user_id = ?"
        parameters: tuple[Any, ...] = (scenario_id,) if include_all else (scenario_id, owner_user_id)
        with self._connect() as connection:
            cursor = connection.execute(
                f"DELETE FROM saved_scenarios WHERE id = ?{scope}", parameters
            )
            return cursor.rowcount > 0

    @staticmethod
    def _public_user(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "username": row["username"],
            "role": row["role"],
            "is_active": bool(row["is_active"]),
            "created_at": row["created_at"],
        }

    def create_user(
        self, username: str, password_salt: bytes, password_hash: bytes, role: str,
    ) -> dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO users(username, password_salt, password_hash, role, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (username, password_salt, password_hash, role, now),
            )
            user_id = cursor.lastrowid
            if role == "admin":
                connection.execute(
                    "UPDATE saved_scenarios SET owner_user_id = ? WHERE owner_user_id IS NULL",
                    (user_id,),
                )
            row = connection.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return self._public_user(row)

    def get_user_by_username(self, username: str) -> sqlite3.Row | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM users WHERE username = ? COLLATE NOCASE", (username,)
            ).fetchone()
        return row

    def get_user(self, user_id: int) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return self._public_user(row) if row is not None else None

    def list_users(self) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM users ORDER BY created_at, id"
            ).fetchall()
        return [self._public_user(row) for row in rows]

    def update_user(
        self, user_id: int, *, role: str, is_active: bool,
        password_salt: bytes | None = None,
        password_hash: bytes | None = None,
    ) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT role, is_active FROM users WHERE id = ?", (user_id,)
            ).fetchone()
            if row is None:
                return None
            role_changed = row["role"] != role
            removing_admin = row["role"] == "admin" and row["is_active"] and (
                role != "admin" or not is_active
            )
            if removing_admin:
                active_admins = connection.execute(
                    "SELECT COUNT(*) FROM users WHERE role = 'admin' AND is_active = 1"
                ).fetchone()[0]
                if active_admins <= 1:
                    raise ValueError("The last active administrator cannot be demoted or disabled.")
            if (password_salt is None) != (password_hash is None):
                raise ValueError("Password salt and hash must be supplied together.")
            if password_salt is None:
                connection.execute(
                    "UPDATE users SET role = ?, is_active = ? WHERE id = ?",
                    (role, int(is_active), user_id),
                )
            else:
                connection.execute(
                    """
                    UPDATE users
                    SET role = ?, is_active = ?, password_salt = ?, password_hash = ?
                    WHERE id = ?
                    """,
                    (role, int(is_active), password_salt, password_hash, user_id),
                )
            if not is_active or role_changed or password_salt is not None:
                connection.execute("DELETE FROM user_sessions WHERE user_id = ?", (user_id,))
            updated = connection.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return self._public_user(updated)

    def update_user_password(
        self, user_id: int, password_salt: bytes, password_hash: bytes,
    ) -> bool:
        with self._connect() as connection:
            cursor = connection.execute(
                "UPDATE users SET password_salt = ?, password_hash = ? WHERE id = ?",
                (password_salt, password_hash, user_id),
            )
            if cursor.rowcount:
                connection.execute("DELETE FROM user_sessions WHERE user_id = ?", (user_id,))
            return cursor.rowcount > 0

    def create_session(
        self, token_hash: str, user_id: int, csrf_token: str,
        created_at: str, expires_at: str,
    ) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO user_sessions(token_hash, user_id, csrf_token, created_at, expires_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (token_hash, user_id, csrf_token, created_at, expires_at),
            )

    def get_session(self, token_hash: str, now: str) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT s.csrf_token, s.expires_at, u.*
                FROM user_sessions AS s
                JOIN users AS u ON u.id = s.user_id
                WHERE s.token_hash = ? AND s.expires_at > ? AND u.is_active = 1
                """,
                (token_hash, now),
            ).fetchone()
        if row is None:
            return None
        user = self._public_user(row)
        return {"user": user, "csrf_token": row["csrf_token"], "expires_at": row["expires_at"]}

    def delete_session(self, token_hash: str) -> None:
        with self._connect() as connection:
            connection.execute("DELETE FROM user_sessions WHERE token_hash = ?", (token_hash,))

    def delete_expired_sessions(self, now: str) -> int:
        with self._connect() as connection:
            cursor = connection.execute(
                "DELETE FROM user_sessions WHERE expires_at <= ?", (now,)
            )
            return cursor.rowcount
