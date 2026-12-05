"""Standalone CLI: python tools/generate.py --seed 42 [--config config.json]."""

import argparse
import importlib.util
import json
from pathlib import Path
import sys


def main():
    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location("aps", root / "__init__.py", submodule_search_locations=[str(root)])
    package = importlib.util.module_from_spec(spec)
    sys.modules["aps"] = package
    spec.loader.exec_module(package)
    from aps.core.catalog import Catalog
    from aps.core.schema import ValidationError, object_value
    from aps.core.storage import read_json

    parser = argparse.ArgumentParser(description="APS model-free prompt generator")
    parser.add_argument("--seed", type=int, help="-1 or 0..2^53-1 (overrides config)")
    parser.add_argument("--config", type=Path, help="UTF-8 configuration JSON")
    parser.add_argument("--user-data", type=Path, help="explicit user catalog root")
    parser.add_argument("--reroll", help="reroll one field using config's resolved snapshot")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        config = read_json(args.config) if args.config else {}
        object_value(config, "config")
        if args.seed is not None:
            config["seed"] = args.seed
        catalog = Catalog.load(user_root=args.user_data)
        operation = {"type": "reroll", "field": args.reroll} if args.reroll else None
        result = package.generate_prompt(config, catalog, operation=operation)
        print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2, allow_nan=False))
    except (ValidationError, OSError, ValueError) as exc:
        print(f"APS: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
