import copy
from pathlib import Path
import tempfile
import unittest

from aps.config import COLLECTIONS
from aps.core.catalog import Catalog
from aps.core.schema import ValidationError
from aps.core.storage import atomic_write_json


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.catalog = Catalog.load()

    def test_original_data_is_valid_and_references_exist(self):
        self.assertEqual(sum(len(self.catalog.entries(key)) for key in COLLECTIONS), 31)
        for item in self.catalog.entries("character"):
            self.assertEqual(item["work"], "APS Originals")
            self.catalog.get("outfit", item["default_outfit"])
            self.catalog.get("expression", item["default_expression"])

    def test_user_data_addition_does_not_modify_builtin(self):
        digest = self.catalog.digest
        with tempfile.TemporaryDirectory() as directory:
            entry = dict(schema_version=1, id="user_pose", name="User Pose", enabled=True, body=["kneeling"])
            path = Path(directory) / "poses" / "user_pose.json"
            atomic_write_json(path, entry)
            before = path.read_bytes()
            combined = Catalog.load(user_root=directory)
            self.assertEqual(combined.get("pose", "user_pose")["body"], ["kneeling"])
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(Catalog.load().digest, digest)

    def test_collision_requires_explicit_override(self):
        with tempfile.TemporaryDirectory() as directory:
            entry = self.catalog.entries("pose")[0]
            path = Path(directory) / "poses" / "override.json"
            atomic_write_json(path, entry)
            with self.assertRaisesRegex(ValidationError, "explicit overrides"):
                Catalog.load(user_root=directory)
            entry.update(overrides=entry["id"], name="My customized pose")
            atomic_write_json(path, entry)
            self.assertEqual(Catalog.load(user_root=directory).get("pose", entry["id"])["name"], "My customized pose")

    def test_corrupted_data_identifies_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "poses" / "bad.json"
            path.parent.mkdir()
            path.write_text('{"broken":', encoding="utf-8")
            with self.assertRaises(ValidationError) as caught:
                Catalog.load(user_root=directory)
            self.assertIn("bad.json", str(caught.exception))

    def test_missing_reference_and_duplicate_global_id_are_rejected(self):
        character = self.catalog.entries("character")[0]
        with self.assertRaisesRegex(ValidationError, "missing reference"):
            Catalog({"character": [character]}, self.catalog.profile)
        a = self.catalog.entries("pose")[0]
        b = self.catalog.entries("expression")[0]
        b["id"] = a["id"]
        with self.assertRaisesRegex(ValidationError, "duplicate global"):
            Catalog({"pose": [a], "expression": [b]}, self.catalog.profile)

    def test_order_independent_digest(self):
        entries = {category: list(reversed(self.catalog.entries(category))) for category in COLLECTIONS}
        self.assertEqual(Catalog(entries, self.catalog.profile).digest, self.catalog.digest)

    def test_future_schema_has_file_context(self):
        with tempfile.TemporaryDirectory() as directory:
            entry = copy.deepcopy(self.catalog.entries("pose")[0])
            entry["schema_version"] = 2
            atomic_write_json(Path(directory) / "poses" / "future.json", entry)
            with self.assertRaisesRegex(ValidationError, "future.json.*unsupported schema_version"):
                Catalog.load(user_root=directory)
