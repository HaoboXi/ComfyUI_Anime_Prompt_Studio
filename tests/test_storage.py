from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from aps.core.schema import ValidationError
from aps.core.storage import JsonStore, atomic_write_json, migrate_json, read_json


class StorageTests(unittest.TestCase):
    def test_update_retains_exact_previous_json_backup(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            atomic_write_json(path, {"schema_version": 1, "value": "old"})
            before = path.read_bytes()
            atomic_write_json(path, {"schema_version": 1, "value": "new"})
            backups = list((path.parent / "backups").glob("*.json"))
            self.assertEqual(len(backups), 1)
            self.assertEqual(backups[0].read_bytes(), before)
            self.assertEqual(read_json(path)["value"], "new")

    def test_replace_failure_preserves_old_file_and_cleans_temp(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            atomic_write_json(path, {"value": "old"})
            original = path.read_bytes()
            import os
            replace = os.replace

            def fail_target(source, destination):
                if Path(destination) == path:
                    raise OSError("simulated disk failure")
                return replace(source, destination)

            with patch("aps.core.storage.os.replace", side_effect=fail_target):
                with self.assertRaisesRegex(OSError, "simulated disk failure"):
                    atomic_write_json(path, {"value": "new"})
            self.assertEqual(original, path.read_bytes())
            self.assertEqual(list(path.parent.glob("*.tmp")), [])

    def test_serialization_failure_does_not_touch_old_data(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "x.json"
            atomic_write_json(path, {"value": 1})
            before = path.read_bytes()
            with self.assertRaises(ValueError):
                atomic_write_json(path, {"value": float("nan")})
            self.assertEqual(path.read_bytes(), before)

    def test_corrupted_user_data_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "x.json"
            path.write_bytes(b"{invalid}")
            with self.assertRaises(ValidationError):
                atomic_write_json(path, {"new": True})
            self.assertEqual(path.read_bytes(), b"{invalid}")

    def test_duplicate_keys_and_nonfinite_numbers_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "x.json"
            for payload in (b'{"x": 1, "x": 2}', b'{"x": NaN}', b'{"x": Infinity}'):
                path.write_bytes(payload)
                with self.assertRaises(ValidationError):
                    read_json(path)

    def test_revision_conflict_and_backup(self):
        with tempfile.TemporaryDirectory() as directory:
            store = JsonStore(directory)
            first = store.save("presets", "sample", {"schema_version": 1, "value": "one"})
            self.assertEqual(first["revision"], 1)
            with self.assertRaisesRegex(ValidationError, "revision conflict"):
                store.save("presets", "sample", {"schema_version": 1, "value": "wrong"})
            updated = store.save("presets", "sample", {"schema_version": 1, "value": "two"}, expected_revision=1)
            self.assertEqual(updated["revision"], 2)
            self.assertEqual(store.read("presets", "sample")["value"], "two")

    def test_concurrent_updates_cannot_lose_revisions(self):
        with tempfile.TemporaryDirectory() as directory:
            store = JsonStore(directory)
            store.save("presets", "sample", {"schema_version": 1})

            def update(_):
                try:
                    store.save("presets", "sample", {"schema_version": 1}, expected_revision=1)
                    return "saved"
                except ValidationError as exc:
                    return exc.code

            with ThreadPoolExecutor(max_workers=4) as executor:
                outcomes = list(executor.map(update, range(4)))
            self.assertEqual(outcomes.count("saved"), 1)
            self.assertEqual(outcomes.count("REVISION_CONFLICT"), 3)

    def test_strict_ids_block_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            store = JsonStore(directory)
            for invalid in ("../escape", "a/b", "C:\\x", "%2e%2e", "https://example.com", "", "A"):
                with self.subTest(invalid=invalid), self.assertRaises(ValidationError):
                    store.path("presets", invalid)

    def test_migration_is_backed_up_and_future_versions_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "old.json"
            atomic_write_json(path, {"schema_version": 0, "favorite": "a"})
            before = path.read_bytes()
            result = migrate_json(path, {0: lambda value: {"schema_version": 1, "favorites": [value["favorite"]]}})
            self.assertEqual(result["favorites"], ["a"])
            self.assertEqual(next((path.parent / "backups").glob("*.json")).read_bytes(), before)
            atomic_write_json(path, {"schema_version": 2})
            with self.assertRaisesRegex(ValidationError, "future schema"):
                migrate_json(path, {})

    def test_failed_migration_preserves_original(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "old.json"
            atomic_write_json(path, {"schema_version": 0})
            before = path.read_bytes()
            with self.assertRaisesRegex(ValidationError, "advance one version"):
                migrate_json(path, {0: lambda value: {"schema_version": 5}})
            self.assertEqual(path.read_bytes(), before)
