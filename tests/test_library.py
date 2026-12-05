from pathlib import Path
import tempfile
import unittest

from aps.core.library import UserLibrary
from aps.core.schema import ValidationError


class LibraryTests(unittest.TestCase):
    def test_preset_save_load_revision_delete_backup(self):
        with tempfile.TemporaryDirectory() as directory:
            library = UserLibrary(directory)
            self.assertEqual(library.presets(), [])
            first = library.save_preset("sample", "My sample", {"seed": 42}, 0)
            self.assertEqual(first["revision"], 1)
            self.assertEqual(library.presets()[0]["config"]["seed"], 42)
            with self.assertRaisesRegex(ValidationError, "revision conflict"):
                library.save_preset("sample", "Overwrite", {}, 0)
            with self.assertRaisesRegex(ValidationError, "revision conflict"):
                library.delete_preset("sample", 2)
            library.delete_preset("sample", 1)
            self.assertEqual(library.presets(), [])
            self.assertEqual(len(list((Path(directory) / "presets" / "backups").glob("*.json"))), 1)

    def test_favorites_are_versioned_persistent_and_validated(self):
        with tempfile.TemporaryDirectory() as directory:
            library = UserLibrary(directory)
            self.assertEqual(library.favorites()["revision"], 0)
            result = library.toggle_favorite("character", "original_blue_traveler", 0)
            self.assertEqual(len(result["items"]), 1)
            self.assertEqual(UserLibrary(directory).favorites(), result)
            with self.assertRaises(ValidationError):
                library.toggle_favorite("character", "original_blue_traveler", 0)
            self.assertEqual(library.toggle_favorite("character", "original_blue_traveler", 1)["items"], [])
            for category, entry_id in (([], "calm"), ("expression", "../../secret"), ("expression", "missing")):
                with self.subTest(category=category), self.assertRaises(ValidationError):
                    library.toggle_favorite(category, entry_id, 2)

    def test_two_user_roots_are_isolated(self):
        with tempfile.TemporaryDirectory() as directory:
            a, b = UserLibrary(Path(directory) / "a"), UserLibrary(Path(directory) / "b")
            a.save_preset("private_a", "A", {}, 0)
            a.toggle_favorite("expression", "calm", 0)
            self.assertEqual(b.presets(), [])
            self.assertEqual(b.favorites()["items"], [])

    def test_invalid_preset_never_creates_file(self):
        with tempfile.TemporaryDirectory() as directory:
            library = UserLibrary(directory)
            for entry_id, name, config in (("../escape", "A", {}), ("valid", "", {}), ("valid", "A", []), ("valid", "A", {"seed": True})):
                with self.subTest(entry_id=entry_id, config=config), self.assertRaises(ValidationError):
                    library.save_preset(entry_id, name, config, 0)
            self.assertEqual(list(Path(directory).rglob("*.json")), [])
