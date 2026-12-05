"""Strict standard-library validation shared by data loading and generation."""

import math
import re
from copy import deepcopy

from ..config import APPEARANCE, COLLECTIONS, COMPONENTS, FIELDS, MAX_SEED, MAX_TEXT, POSE_PARTS
from .tokens import split_prompt

ID_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")


class ValidationError(ValueError):
    def __init__(self, message, field="", code="INVALID_CONFIG"):
        self.field, self.code = field, code
        super().__init__(f"{field}: {message}" if field else message)


def require(condition, message, field="", code="INVALID_CONFIG"):
    if not condition:
        raise ValidationError(message, field, code)


def object_value(value, field):
    require(isinstance(value, dict), "expected object", field)
    return value


def identifier(value, field="id"):
    require(isinstance(value, str) and ID_RE.fullmatch(value) is not None, "invalid ID", field)
    return value


def number(value, field, maximum=None):
    require(type(value) in (int, float), "expected finite nonnegative number", field)
    try:
        finite = math.isfinite(value)
    except OverflowError:
        finite = False
    require(finite and value >= 0 and (maximum is None or value <= maximum),
            f"number outside [0, {maximum if maximum is not None else 'infinity'})", field)
    return value


def integer(value, field, minimum=0, maximum=MAX_SEED):
    require(type(value) is int and minimum <= value <= maximum, "integer outside allowed range", field)
    return value


def text(value, field, allow_empty=True):
    require(isinstance(value, str), "expected string of at most 32 KiB", field)
    try:
        encoded = value.encode("utf-8")
    except UnicodeError as exc:
        raise ValidationError("invalid Unicode string", field) from exc
    require(len(encoded) <= MAX_TEXT, "expected string of at most 32 KiB", field)
    require(allow_empty or bool(value.strip()), "must not be empty", field)
    require("\x00" not in value, "NUL is not allowed", field)
    return value


def tags(value, field):
    require(isinstance(value, list) and len(value) <= 256, "expected at most 256 tags", field)
    for i, item in enumerate(value):
        text(item, f"{field}[{i}]", allow_empty=False)
    return value


def version(value):
    require(type(value) is int and value == 1, "unsupported schema_version", "schema_version", "UNSUPPORTED_VERSION")


def validate_entry(entry, category):
    object_value(entry, category)
    common = {"schema_version", "id", "name", "enabled", "weight", "tags", "constraints", "overrides"}
    extra = {"character": {"work", "appearance", "default_outfit", "default_expression", "preview"},
             "outfit": {"category", "components"}, "pose": set(POSE_PARTS)}.get(category, set())
    require(set(entry) <= common | extra, "unknown catalog entry fields", category)
    version(entry.get("schema_version"))
    identifier(entry.get("id"))
    text(entry.get("name"), "name", False)
    require(type(entry.get("enabled")) is bool, "expected boolean", "enabled")
    number(entry.get("weight", 1.0), "weight")
    tags(entry.get("tags", []), "tags")
    constraints = object_value(entry.get("constraints", {}), "constraints")
    for tag, declaration in constraints.items():
        text(tag, "constraints.tag", False)
        validate_constraints(declaration)
    if "overrides" in entry:
        identifier(entry["overrides"], "overrides")
        require(entry["overrides"] == entry["id"], "override ID must equal entry ID", "overrides")
    if category == "character":
        text(entry.get("work"), "work", False)
        appearance = object_value(entry.get("appearance"), "appearance")
        require(set(appearance) <= set(APPEARANCE), "unknown appearance field", "appearance")
        for key, value in appearance.items():
            tags(value, f"appearance.{key}")
        for key in ("default_outfit", "default_expression"):
            if entry.get(key) is not None:
                identifier(entry[key], key)
        require(entry.get("preview") is None, "Stage 1 only supports placeholder previews", "preview")
    elif category == "outfit":
        identifier(entry.get("category"), "category")
        parts = object_value(entry.get("components"), "components")
        require(set(parts) <= set(COMPONENTS), "unknown outfit component", "components")
        for key, value in parts.items():
            tags(value, f"components.{key}")
    elif category == "pose":
        for key in POSE_PARTS:
            tags(entry.get(key, []), key)
    available = set(entry.get("tags", []))
    for parts in (entry.get("appearance", {}), entry.get("components", {})):
        for values in parts.values():
            available.update(values)
    if category == "pose":
        for key in POSE_PARTS:
            available.update(entry.get(key, []))
    require(set(constraints) <= available, "constraint references a missing tag", "constraints")
    require(all(len(split_prompt(value)) == 1 for value in available), "catalog tags must be separate array items, not comma-separated bundles", "tags")
    return entry


SECTIONS = ("quality", "count", "identity", "appearance", "outfit", "body", "hands",
            "expression", "gaze", "composition", "scene", "lighting", "style", "user")


def validate_profile(profile):
    object_value(profile, "profile")
    version(profile.get("schema_version"))
    identifier(profile.get("id"))
    require(profile["id"] == "illustrious_xl", "unsupported adapter", "profile.id")
    order = profile.get("positive_order")
    require(isinstance(order, list) and len(order) == len(SECTIONS)
            and all(isinstance(item, str) for item in order) and set(order) == set(SECTIONS),
            "positive_order must contain each section exactly once", "positive_order")
    tags(profile.get("quality"), "quality")
    tags(profile.get("negative"), "negative")
    multi = profile.get("multi_select", [])
    require(isinstance(multi, list) and all(x in COLLECTIONS for x in multi), "invalid multi_select", "multi_select")
    return profile


def category_of(field):
    return field.split(".")[0]


def config_with_overrides(config, model_profile, seed):
    """Node/API outer controls take precedence over persisted panel state."""
    object_value(config, "config")
    result = deepcopy(config)
    result.update(model_profile=model_profile, seed=seed)
    return normalize_config(result)


CONSTRAINT_KEYS = {"slot", "exclusive_group", "incompatible_with", "requires", "priority", "severity"}


def validate_constraints(value):
    object_value(value, "constraints")
    require(set(value) <= CONSTRAINT_KEYS, "unknown constraint keys", "constraints")
    for key in ("slot", "exclusive_group"):
        if key in value:
            identifier(value[key], key)
    for key in ("incompatible_with", "requires"):
        if key in value:
            tags(value[key], key)
    if "priority" in value:
        integer(value["priority"], "priority", 0, 1000)
    if "severity" in value:
        require(value["severity"] in ("info", "warning", "error"), "invalid severity", "severity")


def validate_record(record, field=None):
    object_value(record, "record")
    base = {"text", "field_id", "section", "source", "locked", "subject_id", "moment_id"}
    require(base <= set(record) <= base | CONSTRAINT_KEYS, "invalid tag record fields", "record")
    text(record["text"], "record.text", False)
    require(isinstance(record["field_id"], str) and record["field_id"] in FIELDS, "unknown record field", "record.field_id")
    require(field is None or record["field_id"] == field, "invalid record scope", "record.field_id")
    require(record["section"] in SECTIONS, "invalid record section", "record.section")
    require(record["source"] in ("random", "manual", "binding"), "invalid source", "record.source")
    require(type(record["locked"]) is bool, "invalid locked flag", "record.locked")
    identifier(record["subject_id"], "record.subject_id")
    identifier(record["moment_id"], "record.moment_id")
    validate_constraints({key: record[key] for key in CONSTRAINT_KEYS if key in record})
    return record


def validate_decisions(value):
    object_value(value, "repair_decisions")
    require(len(value) <= 256, "too many repair decisions", "repair_decisions")
    for issue_id, ids in value.items():
        identifier(issue_id, "repair_decisions.id")
        require(isinstance(ids, list) and 0 < len(ids) <= 32, "invalid repair target list", "repair_decisions")
        for record_id in ids:
            identifier(record_id, "repair_decisions.record_id")


def validate_snapshot(value, field):
    object_value(value, field)
    require(set(value) == {"ids", "tags", "source"}, "snapshot requires ids, tags, source", field)
    require(isinstance(value["ids"], list) and len(value["ids"]) <= 32, "invalid IDs", field)
    for item in value["ids"]:
        identifier(item, field)
    require(value["source"] in ("random", "manual", "binding", "off"), "invalid source", field)
    require(isinstance(value["tags"], list) and len(value["tags"]) <= 256, "invalid records", field)
    for record in value["tags"]:
        validate_record(record, field)
    return value


def normalize_config(config):
    object_value(config, "config")
    allowed = {"schema_version", "model_profile", "seed", "selections", "category_weights", "field_weights",
               "candidate_weights", "locked_fields", "locked_values", "reroll_counters", "resolved_values",
               "binding", "user_positive", "user_negative", "manual_overrides", "validation_mode", "repair_decisions", "required_fields"}
    require(set(config) <= allowed, "unknown configuration keys", "config")
    result = deepcopy(config)
    result.setdefault("schema_version", 1)
    version(result["schema_version"])
    result.setdefault("model_profile", "illustrious_xl")
    require(result["model_profile"] == "illustrious_xl", "unsupported model_profile", "model_profile")
    result.setdefault("seed", 0)
    integer(result["seed"], "seed", -1)
    for key in ("selections", "category_weights", "field_weights", "candidate_weights", "locked_values",
                "reroll_counters", "resolved_values"):
        object_value(result.setdefault(key, {}), key)
    for key in ("selections", "field_weights", "candidate_weights", "locked_values", "reroll_counters", "resolved_values"):
        require(set(result[key]) <= set(FIELDS), "unknown field", key)
    require(set(result["category_weights"]) <= {category_of(f) for f in FIELDS}, "unknown category", "category_weights")
    for field, value in result["selections"].items():
        object_value(value, f"selections.{field}")
        mode = value.get("mode")
        require(mode in ("random", "selected", "custom", "off"), "invalid selection mode", field)
        keys = {"mode", "ids"} if mode == "selected" else {"mode", "tags"} if mode == "custom" else {"mode"}
        require(keys <= set(value) <= keys | ({"constraints"} if mode == "custom" else set()), "invalid selection fields", field)
        if mode == "selected":
            require(field in COLLECTIONS, "appearance fields use custom tags", field)
            require(isinstance(value["ids"], list) and 0 < len(value["ids"]) <= 32, "invalid selection IDs", field)
            require(len(value["ids"]) == len(set(value["ids"])) if all(isinstance(x, str) for x in value["ids"]) else False,
                    "IDs must be distinct strings", field)
            for entry_id in value["ids"]:
                identifier(entry_id, field)
        if mode == "custom":
            tags(value["tags"], field)
            constraints = object_value(value.get("constraints", {}), f"{field}.constraints")
            for tag, declaration in constraints.items():
                text(tag, "constraints.tag", False)
                validate_constraints(declaration)
            available = {tag for raw_tag in value["tags"] for tag in split_prompt(raw_tag)}
            require(set(constraints) <= available, "constraint references a missing custom tag", field)
    for key in ("category_weights", "field_weights"):
        for field, value in result[key].items():
            number(value, f"{key}.{field}", 1)
    for field, values in result["candidate_weights"].items():
        require(field in COLLECTIONS, "appearance has no candidate catalog", field)
        object_value(values, f"candidate_weights.{field}")
        for entry_id, value in values.items():
            identifier(entry_id, field)
            number(value, f"candidate_weights.{field}.{entry_id}")
    for field, value in result["reroll_counters"].items():
        integer(value, f"reroll_counters.{field}")
    for key in ("locked_values", "resolved_values"):
        for field, value in result[key].items():
            validate_snapshot(value, field)
    locked = result.setdefault("locked_fields", [])
    require(isinstance(locked, list) and all(isinstance(x, str) and x in FIELDS for x in locked), "invalid locked fields", "locked_fields")
    require(len(locked) == len(set(locked)), "duplicate locked field", "locked_fields")
    for field in locked:
        require(field in result["locked_values"], "locked field requires a snapshot", field)
    binding = object_value(result.setdefault("binding", {}), "binding")
    require(set(binding) <= {"appearance", "outfit"}, "unknown binding", "binding")
    require(binding.setdefault("appearance", "follow_character") in ("follow_character", "independent"), "invalid appearance binding", "binding")
    require(binding.setdefault("outfit", "prefer_default") in ("prefer_default", "independent"), "invalid outfit binding", "binding")
    for key in ("user_positive", "user_negative"):
        text(result.setdefault(key, ""), key)
    overrides = object_value(result.setdefault("manual_overrides", {}), "manual_overrides")
    require(set(overrides) <= {"positive", "negative"}, "unknown override", "manual_overrides")
    for key in ("positive", "negative"):
        if overrides.setdefault(key, None) is not None:
            text(overrides[key], f"manual_overrides.{key}")
    require(result.setdefault("validation_mode", "warn") in ("warn", "auto_fix", "manual"), "invalid validation mode", "validation_mode")
    validate_decisions(result.setdefault("repair_decisions", {}))
    required = result.setdefault("required_fields", [])
    require(isinstance(required, list) and all(isinstance(field, str) and field in FIELDS for field in required)
            and len(required) == len(set(required)), "invalid required fields", "required_fields")
    return result
