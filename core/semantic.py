"""Scoped rule evaluation with auditable, conservative repairs."""

from copy import deepcopy
from dataclasses import dataclass
import hashlib
import itertools
import re

from ..config import APPEARANCE, COLLECTIONS, COMPONENTS, FIELDS, POSE_PARTS
from .rules import RuleSet
from .schema import require, validate_decisions, validate_record
from .storage import canonical_bytes

MAX_ISSUES = 256


def tag_key(value):
    value = value.strip()
    weighted = re.fullmatch(r"\(([^():,\[\]{}]+):(\d+(?:\.\d+)?)\)", value)
    return weighted.group(1).strip() if weighted and float(weighted.group(2)) > 0 else value


def stable_id(prefix, value):
    return prefix + hashlib.sha256(canonical_bytes(value)).hexdigest()[:24]


def local_known_tags(catalog, rules):
    known = rules.known_tags() | set(catalog.profile["quality"]) | set(catalog.profile["negative"])
    for category in COLLECTIONS:
        for entry in catalog.entries(category):
            known.update(entry.get("tags", []))
            if category == "character":
                for part in APPEARANCE:
                    known.update(entry["appearance"].get(part, []))
            elif category == "outfit":
                for part in COMPONENTS:
                    known.update(entry["components"].get(part, []))
            elif category == "pose":
                for part in POSE_PARTS:
                    known.update(entry.get(part, []))
    return known


def matches(record, selector):
    return (not selector.get("fields") or record["field_id"] in selector["fields"]) and (
        not selector.get("slots") or record.get("slot") in selector["slots"]) and (
        not selector.get("tags") or tag_key(record["text"]) in selector["tags"])


def scope(record):
    return record["subject_id"], record["moment_id"]


@dataclass
class SemanticResult:
    records: list
    report: list
    rules_digest: str


def validate_records(records, *, mode="warn", decisions=None, required_fields=(), rules=None,
                     known_tags=None, mutable_fields=None, expected_appearance=None):
    require(mode in ("warn", "auto_fix", "manual"), "invalid validation mode", "mode")
    require(isinstance(records, list) and len(records) <= 4096, "expected at most 4096 structured records", "records")
    for record in records:
        validate_record(record)
    require(isinstance(required_fields, (list, tuple)) and all(isinstance(field, str) and field in FIELDS for field in required_fields), "invalid required fields")
    validate_decisions({} if decisions is None else decisions)
    rules = rules or RuleSet.load()
    values = deepcopy(records)
    ids = [stable_id("tag_", [index, record]) for index, record in enumerate(values)]
    alive, report, used = set(range(len(values))), [], set()
    truncated = False

    def emit(item):
        nonlocal truncated
        if len(report) >= MAX_ISSUES:
            truncated = True
            return False
        report.append(item)
        return True

    def protected(index):
        return values[index]["locked"] or (mutable_fields is not None and values[index]["field_id"] not in mutable_fields)

    def item_for(code, indexes, message, severity="warning"):
        return {"id": stable_id("issue_", [code, [ids[i] for i in indexes]]), "code": code,
                "severity": severity, "fields": sorted({values[i]["field_id"] for i in indexes}),
                "message": message, "scope": {"subject_id": values[indexes[0]]["subject_id"], "moment_id": values[indexes[0]]["moment_id"]} if indexes else None,
                "records": [{"id": ids[i], **deepcopy(values[i])} for i in indexes],
                "action": "preserve", "before": [values[i]["text"] for i in indexes],
                "after": None, "resolved": False, "options": []}

    def conflict(rule_id, code, a, b, severity="warning", duplicate=False, repairable=True):
        if a not in alive or b not in alive:
            return True
        severity_rank = {"info": 0, "warning": 1, "error": 2}
        severity = max((severity, values[a].get("severity", "info"), values[b].get("severity", "info")), key=severity_rank.get)
        item = item_for(code, [a, b], f"Rule {rule_id}: conflicting structured values." if not duplicate else "Exact duplicate in the same structured slot.", severity)
        item["id"] = stable_id("issue_", [rule_id, code, [ids[a], ids[b]]])
        item["auto_fix_allowed"] = repairable
        if not repairable:
            item["message"] = f"Rule {rule_id}: potential scoped incompatibility; manual review required, no automatic deletion."
        removable = [i for i in (a, b) if not protected(i)]
        item["options"] = [{"label": f"移除 {values[i]['text']}，保留另一项", "remove": [ids[i]]} for i in removable]
        remove = None
        if mode == "manual" and item["id"] in (decisions or {}):
            chosen = decisions[item["id"]]
            require(any(option["remove"] == chosen for option in item["options"]), "repair choice is invalid or targets locked/frozen content", "repair_decisions")
            used.add(item["id"])
            remove = next(i for i in removable if ids[i] == chosen[0])
        elif mode == "auto_fix" and repairable:
            if len(removable) == 1:
                remove = removable[0]
            elif len(removable) == 2:
                rank = lambda i: (values[i]["source"] == "manual", values[i].get("priority", 0))
                if rank(a) != rank(b):
                    remove = a if rank(a) < rank(b) else b
                elif duplicate or values[a]["source"] != "manual":
                    remove = b
        if remove is not None:
            item.update(action="remove_duplicate" if duplicate else "remove_conflict", after=values[b if remove == a else a]["text"], resolved=True,
                        removed_record_ids=[ids[remove]])
        else:
            item["reason"] = ("Rule requires manual review; automatic repair is disabled." if not repairable else
                              "Locked/frozen content or equally ranked manual choices are preserved; choose a repair explicitly.")
        if not emit(item):
            return False
        if remove is not None:
            alive.remove(remove)
        return True

    # Duplicates are scope/field/slot specific; repeated text on another subject
    # is not evidence of a duplicate structured action.
    duplicate_groups = {}
    for i, record in enumerate(values):
        key = (*scope(record), record["field_id"], record.get("slot"), record["text"])
        duplicate_groups.setdefault(key, []).append(i)
    for indexes in duplicate_groups.values():
        for i in indexes[1:]:
            if not conflict("duplicate", "DUPLICATE_TAG", indexes[0], i, duplicate=True):
                break

    groups = list(rules.data.get("exclusive_groups", []))
    # An explicit group declaration can also describe a small custom vocabulary.
    declared = {record["exclusive_group"] for record in values if record.get("exclusive_group")}
    known_group_ids = {rule["id"] for rule in groups}
    for group_id in sorted(declared - known_group_ids):
        aliases = sorted({tag_key(record["text"]) for record in values if record.get("exclusive_group") == group_id})
        if len(aliases) > 1:
            groups.append({"id": group_id, "code": "DECLARED_EXCLUSIVE_CONFLICT", "explicit_only": True,
                           "members": {f"alternative_{i}": [tag] for i, tag in enumerate(aliases)}, "selector": {}})
    for rule in sorted(groups, key=lambda item: (-item.get("priority", 0), item["id"])):
        if truncated:
            break
        aliases = {tag: name for name, tags in rule["members"].items() for tag in tags}
        buckets = {}
        for i, record in enumerate(values):
            if i not in alive or not matches(record, rule.get("selector", {})):
                continue
            if rule.get("explicit_only") and record.get("exclusive_group") != rule["id"]:
                continue
            if tag_key(record["text"]) in aliases:
                buckets.setdefault(scope(record), []).append(i)
        for indexes in buckets.values():
            for a, b in itertools.combinations(indexes, 2):
                if aliases[tag_key(values[a]["text"])] != aliases[tag_key(values[b]["text"])]:
                    if not conflict(rule["id"], rule["code"], a, b, rule.get("severity", "warning"), repairable=rule.get("auto_fix", True)):
                        break
            if truncated:
                break
    for rule in sorted(rules.data.get("incompatibilities", []), key=lambda item: (-item.get("priority", 0), item["id"])):
        if truncated:
            break
        left = [i for i in alive if matches(values[i], rule["left"])]
        right = [i for i in alive if matches(values[i], rule["right"])]
        for a, b in itertools.product(sorted(left), sorted(right)):
            if a != b and scope(values[a]) == scope(values[b]):
                if not conflict(rule["id"], rule["code"], a, b, rule.get("severity", "warning"), repairable=rule.get("auto_fix", True)):
                    break
    # Per-tag declarations use the same scoped conflict path.
    for a, record in enumerate(values):
        if truncated:
            break
        for b in sorted(alive) if record.get("incompatible_with") else ():
            if a != b and scope(record) == scope(values[b]) and tag_key(values[b]["text"]) in record.get("incompatible_with", []):
                if not conflict("incompatible_with", "DECLARED_INCOMPATIBILITY", a, b, record.get("severity", "warning")):
                    break
        missing = [tag for tag in record.get("requires", []) if not any(scope(values[i]) == scope(record) and tag_key(values[i]["text"]) == tag for i in alive)]
        if a in alive and missing:
            item = item_for("MISSING_REQUIREMENT", [a], f"Requires {missing}; no content is invented.", record.get("severity", "warning"))
            item["requires"] = missing
            emit(item)
    for field in required_fields:
        if not any(values[i]["field_id"] == field for i in alive):
            item = item_for("MISSING_REQUIRED_FIELD", [], f"Required field {field} is empty.")
            item["id"] = stable_id("issue_", ["MISSING_REQUIRED_FIELD", field])
            item["fields"] = [field]
            emit(item)
    for field, expected in (expected_appearance or {}).items():
        indexes = [i for i in sorted(alive) if values[i]["field_id"] == field]
        if indexes and not any(values[i]["locked"] for i in indexes) and [tag_key(values[i]["text"]) for i in indexes] != [tag_key(tag) for tag in expected]:
            item = item_for("BINDING_MISMATCH", indexes, "Appearance differs from the bound character; explicit content is preserved.")
            item["expected"] = expected
            emit(item)
    for i in sorted(alive):
        if truncated:
            break
        if known_tags is not None and tag_key(values[i]["text"]) not in known_tags:
            emit(item_for("UNKNOWN_TAG", [i], "Not in the local catalog/rules; it may be valid and is never deleted for this reason.", "info"))
    for decision_id in sorted(set(decisions or {}) - used):
        emit({"id": decision_id, "code": "STALE_REPAIR_DECISION" if mode == "manual" else "INACTIVE_REPAIR_DECISION", "severity": "info", "fields": [],
              "message": "Repair choice no longer matches a current issue; ignored." if mode == "manual" else "Repair decisions apply only in manual mode; preserved without applying.",
              "action": "preserve", "resolved": False, "before": None, "after": None, "options": []})
    if truncated:
        report.append({"code": "REPORT_LIMIT", "severity": "warning", "fields": [], "message": "Issue limit reached; remaining content was preserved and may still contain conflicts.", "action": "preserve", "resolved": False, "before": None, "after": None, "options": []})
    return SemanticResult([values[i] for i in sorted(alive)], report, rules.digest)
