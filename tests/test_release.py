from pathlib import Path
import tempfile
import unittest
import zipfile

from aps.core.schema import ValidationError
from aps.integration.release import PACKAGE_ROOT, ROOT_FILES, DIRECTORIES, build_release, extract_release, payload_files, verify_release

ROOT = Path(__file__).resolve().parents[1]


class ReleaseTests(unittest.TestCase):
    def test_payload_excludes_user_data_caches_and_weights(self):
        names = [path.relative_to(ROOT).as_posix() for path in payload_files(ROOT)]
        self.assertIn("js/extension.js", names)
        self.assertIn("data/rules/illustrious_xl.json", names)
        self.assertTrue(all(not any(part in (".runtime", ".git", "node_modules", "user_data", "__pycache__") for part in Path(name).parts) for name in names))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ROOT_FILES:
                (root / name).write_bytes((ROOT / name).read_bytes())
            for name in DIRECTORIES:
                (root / name).mkdir()
            (root / "data" / "accidental.safetensors").write_bytes(b"not a model")
            with self.assertRaisesRegex(ValidationError, "weights"):
                payload_files(root)

    def test_reproducible_zip_and_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            first = build_release(ROOT, Path(directory) / "a")
            second = build_release(ROOT, Path(directory) / "b")
            self.assertEqual(first["sha256"], second["sha256"])
            manifest = verify_release(first["zip"])
            self.assertEqual(manifest["channel"], "candidate")
            self.assertIn("core/engine.py", manifest["files"])
            self.assertTrue(Path(first["checksum"]).read_text().startswith(first["sha256"]))

    def test_verified_extraction_refuses_existing_plugin(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            release = build_release(ROOT, root / "dist")
            installed, manifest = extract_release(release["zip"], root / "custom_nodes")
            self.assertTrue((installed / "__init__.py").is_file())
            self.assertEqual(installed.name, PACKAGE_ROOT)
            before = (installed / "__init__.py").read_bytes()
            with self.assertRaisesRegex(ValidationError, "already exists"):
                extract_release(release["zip"], root / "custom_nodes")
            self.assertEqual((installed / "__init__.py").read_bytes(), before)

    def test_tampered_payload_is_rejected_before_install(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            original = build_release(ROOT, root)["zip"]
            tampered = root / "tampered.zip"
            with zipfile.ZipFile(original) as source, zipfile.ZipFile(tampered, "w") as target:
                for info in source.infolist():
                    content = source.read(info)
                    if info.filename.endswith("/core/engine.py"):
                        content += b"\n# tampered\n"
                    target.writestr(info, content)
            with self.assertRaisesRegex(ValidationError, "integrity"):
                extract_release(tampered, root / "install")
            self.assertFalse((root / "install").exists())

    def test_traversal_backslashes_and_symlinks_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for index, name in enumerate((f"{PACKAGE_ROOT}/../escape", f"{PACKAGE_ROOT}\\..\\escape", "/absolute", "C:/escape")):
                archive = root / f"bad_{index}.zip"
                with zipfile.ZipFile(archive, "w") as stream:
                    stream.writestr(name, b"bad")
                with self.subTest(name=name), self.assertRaises(ValidationError):
                    verify_release(archive)
            archive = root / "symlink.zip"
            info = zipfile.ZipInfo(f"{PACKAGE_ROOT}/link")
            info.create_system = 3; info.external_attr = 0o120777 << 16
            with zipfile.ZipFile(archive, "w") as stream:
                stream.writestr(info, "outside")
            with self.assertRaisesRegex(ValidationError, "symlink"):
                verify_release(archive)
