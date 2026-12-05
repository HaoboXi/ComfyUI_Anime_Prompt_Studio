import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from aps.core.storage import atomic_write_json


class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        root = Path(__file__).resolve().parents[1]
        return subprocess.run([sys.executable, "-I", "-S", str(root / "tools" / "generate.py"), *args],
                              cwd=root, capture_output=True, encoding="utf-8", timeout=20)

    def test_isolated_cli_sample_config_and_seed_override(self):
        result = self.run_cli("--config", "examples/core_config.json", "--seed", "7")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data["actual_seed"], 7)
        self.assertIn("blue hair", data["positive"])
        self.assertIn("sitting", data["positive"])
        self.assertIn("watermark", data["negative"])

    def test_invalid_config_returns_clear_error_exit(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.json"
            atomic_write_json(path, [])
            result = self.run_cli("--config", str(path), "--seed", "7")
            self.assertEqual(result.returncode, 2)
            self.assertIn("expected object", result.stderr)
            self.assertEqual(result.stdout, "")
