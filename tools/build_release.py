"""Build a local candidate ZIP and SHA-256 sidecar; does not install or publish."""

import importlib.util
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("aps", ROOT / "__init__.py", submodule_search_locations=[str(ROOT)])
aps = importlib.util.module_from_spec(spec)
sys.modules["aps"] = aps
spec.loader.exec_module(aps)

from aps.integration.release import build_release


if __name__ == "__main__":
    result = build_release(ROOT, ROOT / "dist")
    print(f"ZIP: {result['zip']}")
    print(f"SHA256: {result['sha256']}")
    print(f"Payload: {result['payload_file_count']} files; {result['zip_bytes']} bytes; candidate build")
