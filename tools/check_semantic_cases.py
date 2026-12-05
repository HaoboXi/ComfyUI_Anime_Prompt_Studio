"""Evaluate the authored semantic regression matrix, not image/model quality."""

import importlib.util
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("aps", ROOT / "__init__.py", submodule_search_locations=[str(ROOT)])
aps = importlib.util.module_from_spec(spec)
sys.modules["aps"] = aps
spec.loader.exec_module(aps)

from aps.core.semantic import validate_records
from aps.core.storage import atomic_write_json, read_json


def evaluate():
    fixture = read_json(ROOT / "tests" / "fixtures" / "semantic_cases.json")
    outcomes = []
    for case in fixture["cases"]:
        options = dict(case.get("options", {}))
        if "known_tags" in options:
            options["known_tags"] = set(options["known_tags"])
        result = validate_records(case["records"], **options)
        actual = {item["code"] for item in result.report}
        expected = set(case["expected_codes"])
        outcomes.append({"id": case["id"], "expected_codes": sorted(expected), "actual_codes": sorted(actual),
                         "unexpected_codes": sorted(actual - expected), "missing_codes": sorted(expected - actual)})
    return {"schema_version": 1, "plugin_version": aps.__version__, "scope": "authored structured regression cases; not population accuracy or image quality",
            "case_count": len(outcomes), "passed_cases": sum(not row["unexpected_codes"] and not row["missing_codes"] for row in outcomes),
            "cases_with_expected_reports": sum(bool(row["expected_codes"]) for row in outcomes),
            "cases_without_expected_reports": sum(not row["expected_codes"] for row in outcomes),
            "unexpected_code_count": sum(len(row["unexpected_codes"]) for row in outcomes),
            "missing_code_count": sum(len(row["missing_codes"]) for row in outcomes), "cases": outcomes}


if __name__ == "__main__":
    report = evaluate()
    atomic_write_json(ROOT / "docs" / "evidence" / "STAGE4_SEMANTIC_MATRIX.json", report, backup=False)
    print(f"Semantic cases: {report['passed_cases']}/{report['case_count']}; unexpected codes: {report['unexpected_code_count']}; missing codes: {report['missing_code_count']}")
    raise SystemExit(0 if report["passed_cases"] == report["case_count"] else 1)
