import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

from aps.core.seed import draw


class SeedTests(unittest.TestCase):
    def test_field_and_counter_streams_are_independent(self):
        values = {draw(42, field, counter, stream) for field in ("pose", "expression")
                  for counter in (0, 1) for stream in ("candidate", "enabled")}
        self.assertEqual(len(values), 8)
        self.assertTrue(all(0 <= value < 1 for value in values))

    def test_subprocess_reproducibility_and_no_model_imports(self):
        root = Path(__file__).resolve().parents[1]
        # Embedded Python's ._pth excludes cwd; use the same explicit path loader
        # as the CLI rather than accidentally importing site-packages/tests.
        script = ("import importlib.util,json,sys; "
                  f"root={str(root)!r}; "
                  "spec=importlib.util.spec_from_file_location('aps',root+'/__init__.py',submodule_search_locations=[root]); "
                  "module=importlib.util.module_from_spec(spec);sys.modules['aps']=module;spec.loader.exec_module(module); "
                  "print(json.dumps(module.generate_prompt({'seed':42}).to_dict(),sort_keys=True)); "
                  "assert not any(x in sys.modules for x in ('torch','server','aiohttp','folder_paths'))")
        outputs = []
        for hashseed in ("1", "999"):
            env = {**os.environ, "PYTHONHASHSEED": hashseed}
            outputs.append(subprocess.check_output([sys.executable, "-s", "-c", script], cwd=Path(__file__).resolve().parents[1], env=env))
        self.assertEqual(outputs[0], outputs[1])
        self.assertIn("positive", json.loads(outputs[0]))
