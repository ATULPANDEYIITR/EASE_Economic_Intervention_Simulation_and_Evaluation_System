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
            if version > 1:
                raise RuntimeError(
                    f"Database schema version {version} is newer than this EASE application supports."
                )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS saved_scenarios (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL CHECK(length(name) BETWEEN 1 AND 80),
                    notes TEXT NOT NULL DEFAULT '' CHECK(length(notes) <= 500),
                    scenario_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_saved_scenarios_updated "
                "ON saved_scenarios(updated_at DESC, id DESC)"
            )
            connection.execute("PRAGMA user_version = 1")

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
        if version != 1:
            raise RuntimeError(f"Unsupported scenario database schema version: {version}.")
        return {"status": "ok", "schema_version": version}

    def create(
        self, name: str, notes: str, scenario: Mapping[str, Any]
    ) -> dict[str, Any]:
        name, notes = self._validate_details(name, notes)
        scenario_json = self._serialize_scenario(scenario)
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO saved_scenarios(name, notes, scenario_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (name, notes, scenario_json, now, now),
            )
            row = connection.execute(
                "SELECT * FROM saved_scenarios WHERE id = ?", (cursor.lastrowid,)
            ).fetchone()
        return self._to_record(row)

    def update(
        self, scenario_id: int, name: str, notes: str,
        scenario: Mapping[str, Any],
    ) -> dict[str, Any] | None:
        name, notes = self._validate_details(name, notes)
        scenario_json = self._serialize_scenario(scenario)
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._connect() as connection:
            cursor = connection.execute(
                """
                UPDATE saved_scenarios
                SET name = ?, notes = ?, scenario_json = ?, updated_at = ?
                WHERE id = ?
                """,
                (name, notes, scenario_json, now, scenario_id),
            )
            if cursor.rowcount == 0:
                return None
            row = connection.execute(
                "SELECT * FROM saved_scenarios WHERE id = ?", (scenario_id,)
            ).fetchone()
        return self._to_record(row)

    def get(self, scenario_id: int) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM saved_scenarios WHERE id = ?", (scenario_id,)
            ).fetchone()
        return self._to_record(row) if row is not None else None

    def list(
        self, *, query: str = "", limit: int = 25, offset: int = 0,
    ) -> dict[str, Any]:
        if not isinstance(query, str) or len(query) > 100:
            raise ValueError("Search query must be text with at most 100 characters.")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_PAGE_SIZE:
            raise ValueError(f"Page size must be between 1 and {MAX_PAGE_SIZE}.")
        if isinstance(offset, bool) or not isinstance(offset, int) or not 0 <= offset <= 1_000_000:
            raise ValueError("Page offset must be between 0 and 1,000,000.")

        search = query.strip()
        where = ""
        parameters: tuple[Any, ...] = ()
        if search:
            escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            where = "WHERE name LIKE ? ESCAPE '\\'"
            parameters = (f"%{escaped}%",)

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

    def delete(self, scenario_id: int) -> bool:
        with self._connect() as connection:
            cursor = connection.execute(
                "DELETE FROM saved_scenarios WHERE id = ?", (scenario_id,)
            )
            return cursor.rowcount > 0
