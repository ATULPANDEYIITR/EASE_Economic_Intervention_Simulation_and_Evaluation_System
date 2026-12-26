import tempfile
import unittest
from pathlib import Path

from ease.models import Scenario
from ease.auth import AuthService
from ease.storage import ScenarioStore


class ScenarioStoreTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temporary_directory.name) / "data" / "ease.sqlite3"
        self.store = ScenarioStore(self.database_path)
        self.owner = AuthService(self.store).create_user(
            "storage-owner", "StorageOwner#Test2026", "admin",
        )
        self.scenario = Scenario(replications=100, seed=7).to_dict()

    def tearDown(self):
        self.temporary_directory.cleanup()

    def test_create_and_persist_across_store_instances(self):
        record = self.store.create("Baseline policy", "Reference design", self.scenario, owner_user_id=self.owner["id"])
        reopened = ScenarioStore(self.database_path).get(record["id"], owner_user_id=self.owner["id"])
        self.assertEqual(reopened["name"], "Baseline policy")
        self.assertEqual(reopened["notes"], "Reference design")
        self.assertEqual(reopened["scenario"], self.scenario)
        self.assertEqual(reopened["created_at"], reopened["updated_at"])

    def test_update_preserves_creation_time_and_changes_update_time(self):
        record = self.store.create("Draft", "", self.scenario, owner_user_id=self.owner["id"])
        updated = self.store.update(
            record["id"], "Final draft", "Reviewed",
            Scenario(replications=200, seed=9).to_dict(),
            owner_user_id=self.owner["id"],
        )
        self.assertEqual(updated["id"], record["id"])
        self.assertEqual(updated["created_at"], record["created_at"])
        self.assertEqual(updated["name"], "Final draft")
        self.assertEqual(updated["notes"], "Reviewed")
        self.assertEqual(updated["scenario"]["seed"], 9)
        self.assertIsNone(self.store.update(999, "Missing", "", self.scenario, owner_user_id=self.owner["id"]))

    def test_search_and_pagination_return_total_and_stable_records(self):
        self.store.create("Universal", "", self.scenario, owner_user_id=self.owner["id"])
        self.store.create("Targeted 40%", "", self.scenario, owner_user_id=self.owner["id"])
        self.store.create("Targeted 20%", "", self.scenario, owner_user_id=self.owner["id"])
        page = self.store.list(owner_user_id=self.owner["id"], query="Targeted", limit=1, offset=0)
        self.assertEqual(page["total"], 2)
        self.assertEqual(len(page["items"]), 1)
        second_page = self.store.list(owner_user_id=self.owner["id"], query="Targeted", limit=1, offset=1)
        self.assertEqual(second_page["total"], 2)
        self.assertNotEqual(page["items"][0]["id"], second_page["items"][0]["id"])

    def test_search_treats_wildcards_as_literal_characters(self):
        self.store.create("100% universal", "", self.scenario, owner_user_id=self.owner["id"])
        self.store.create("1000 universal", "", self.scenario, owner_user_id=self.owner["id"])
        page = self.store.list(owner_user_id=self.owner["id"], query="%")
        self.assertEqual(page["total"], 1)
        self.assertEqual(page["items"][0]["name"], "100% universal")

    def test_delete_removes_only_the_selected_scenario(self):
        first = self.store.create("First", "", self.scenario, owner_user_id=self.owner["id"])
        second = self.store.create("Second", "", self.scenario, owner_user_id=self.owner["id"])
        self.assertTrue(self.store.delete(first["id"], owner_user_id=self.owner["id"]))
        self.assertFalse(self.store.delete(first["id"], owner_user_id=self.owner["id"]))
        self.assertIsNone(self.store.get(first["id"], owner_user_id=self.owner["id"]))
        self.assertIsNotNone(self.store.get(second["id"], owner_user_id=self.owner["id"]))

    def test_name_notes_search_and_pagination_are_validated(self):
        invalid_cases = [
            ("", "", self.scenario),
            ("   ", "", self.scenario),
            ("x" * 81, "", self.scenario),
            ("Valid", "x" * 501, self.scenario),
            ("Valid", "", {"bad": object()}),
        ]
        for name, notes, scenario in invalid_cases:
            with self.subTest(name=name[:10], notes_length=len(notes)):
                with self.assertRaises(ValueError):
                    self.store.create(name, notes, scenario, owner_user_id=self.owner["id"])
        for arguments in (
            {"limit": 0}, {"limit": 101}, {"offset": -1}, {"offset": 1_000_001},
            {"query": "x" * 101},
        ):
            with self.subTest(arguments=arguments), self.assertRaises(ValueError):
                self.store.list(owner_user_id=self.owner["id"], **arguments)


    def test_existing_version_one_scenarios_are_assigned_to_first_admin(self):
        import sqlite3
        import json
        from datetime import datetime, timezone

        legacy_path = Path(self.temporary_directory.name) / "legacy.sqlite3"
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with sqlite3.connect(legacy_path) as connection:
            connection.execute(
                """
                CREATE TABLE saved_scenarios (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    notes TEXT NOT NULL DEFAULT '',
                    scenario_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                "INSERT INTO saved_scenarios(name,notes,scenario_json,created_at,updated_at) VALUES(?,?,?,?,?)",
                ("Legacy policy", "Keep during migration", json.dumps(self.scenario), now, now),
            )
            connection.execute("PRAGMA user_version = 1")

        migrated = ScenarioStore(legacy_path)
        migrated_auth = AuthService(migrated)
        admin = migrated_auth.create_user(
            "legacy-admin", "LegacyAdmin#Password2026", "admin",
        )
        other_user = migrated_auth.create_user(
            "legacy-analyst", "LegacyAnalyst#Password2026", "analyst",
        )
        record = migrated.get(1, owner_user_id=admin["id"])
        self.assertEqual(record["name"], "Legacy policy")
        self.assertEqual(record["notes"], "Keep during migration")
        self.assertIsNone(migrated.get(1, owner_user_id=other_user["id"]))

    def test_database_uses_versioned_schema_and_index(self):
        import sqlite3

        with sqlite3.connect(self.database_path) as connection:
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            indexes = {
                row[1] for row in connection.execute("PRAGMA index_list(saved_scenarios)")
            }
        self.assertEqual(version, 2)
        self.assertIn("idx_saved_scenarios_owner_updated", indexes)


if __name__ == "__main__":
    unittest.main()
