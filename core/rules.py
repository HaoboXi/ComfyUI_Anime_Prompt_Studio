"""Validated declarative rule data. No executable predicates or network loading."""

import hashlib
from copy import deepcopy

from ..config import DATA_ROOT, FIELDS
from .schema import ValidationError, identifier, integer, object_value, require, tags, text, version
from .storage import canonical_bytes, read_json

SELECTOR_KEYS = {"fields", "slots", "tags"}


def validate_selector(selector):
    object_value(selector, "selector")
    require(set(selector) <= SELECTOR_KEYS, "unknown selector fields", "selector")
    for key in ("fields", "slots", "tags"):
        values = selector.get(key, [])
        tags(values, f"selector.{key}")
        if key == "fields":
            require(all(value in FIELDS for value in values), "unknown field", "selector.fields")
        if key == "slots":
            for value in values:
                identifier(value, "selector.slots")


class RuleSet:
    def __init__(self, data):
        object_value(data, "rules")
        version(data.get("schema_version"))
        identifier(data.get("id"), "rules.id")
        require(set(data) <= {"schema_version", "id", "exclusive_groups", "incompatibilities"}, "unknown rule keys")
        ids = set()
        for kind in ("exclusive_groups", "incompatibilities"):
            items = data.get(kind, [])
            require(isinstance(items, list) and len(items) <= 256, "invalid rule list", kind)
            for rule in items:
                object_value(rule, "rule")
                allowed = {"id", "code", "priority", "severity", "selector", "members", "explicit_only", "auto_fix"} if kind == "exclusive_groups" else {"id", "code", "priority", "severity", "left", "right", "auto_fix"}
                require(set(rule) <= allowed, "unknown rule properties", "rule")
                identifier(rule.get("id"), "rule.id")
                require(rule["id"] not in ids, "duplicate rule ID", "rule.id")
                ids.add(rule["id"])
                text(rule.get("code"), "rule.code", False)
                integer(rule.get("priority", 0), "rule.priority", 0, 1000)
                require(rule.get("severity", "warning") in ("info", "warning", "error"), "invalid severity")
                require(type(rule.get("auto_fix", True)) is bool, "expected boolean", "auto_fix")
                if kind == "exclusive_groups":
                    validate_selector(rule.get("selector", {}))
                    require(type(rule.get("explicit_only", False)) is bool, "expected boolean", "explicit_only")
                    members = object_value(rule.get("members"), "members")
                    require(len(members) >= 2, "group needs at least two alternatives", "members")
                    seen = set()
                    for name, values in members.items():
                        identifier(name, "members")
                        tags(values, "members.tags")
                        require(values and not seen.intersection(values), "empty or ambiguous member aliases", "members")
                        seen.update(values)
                else:
                    validate_selector(rule.get("left"))
                    validate_selector(rule.get("right"))
                    require(rule["left"].get("tags") and rule["right"].get("tags"), "incompatibility needs exact tags")
        self.data = deepcopy(data)
        self.digest = hashlib.sha256(canonical_bytes(self.data)).hexdigest()

    @classmethod
    def load(cls):
        path = DATA_ROOT / "rules" / "illustrious_xl.json"
        try:
            return cls(read_json(path))
        except ValidationError as exc:
            raise ValidationError(str(exc), str(path), "INVALID_RULES") from exc

    def known_tags(self):
        result = set()
        for rule in self.data.get("exclusive_groups", []):
            result.update(tag for aliases in rule["members"].values() for tag in aliases)
        for rule in self.data.get("incompatibilities", []):
            result.update(rule["left"]["tags"])
            result.update(rule["right"]["tags"])
        return result
