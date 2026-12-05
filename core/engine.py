"""Single model-free generation entry point for standalone, nodes and preview."""

from copy import deepcopy
from dataclasses import asdict, dataclass

from ..adapters.illustrious_xl import IllustriousXLAdapter
from ..config import APPEARANCE, COLLECTIONS, ENGINE_VERSION, FIELDS
from .catalog import Catalog
from .randomizer import enabled, weighted_choice
from .resolver import empty, from_entries, from_tags, lock_snapshot
from .schema import category_of, integer, normalize_config, require, validate_snapshot
from .seed import actual_seed
from .rules import RuleSet
from .semantic import local_known_tags, tag_key, validate_records
from .validator import validate_prompt_text
from .tokens import split_prompt


@dataclass
class GenerationResult:
    schema_version: int
    positive: str
    negative: str
    generated_positive: str
    generated_negative: str
    actual_seed: int
    metadata: dict
    report: list

    def to_dict(self):
        return asdict(self)


def issue(code, field, message):
    return {"code": code, "severity": "warning", "fields": [field], "message": message,
            "action": "preserve" if code.startswith("LOCKED") else "none", "before": None,
            "after": None, "resolved": False}


def _validate_references(config, catalog):
    for field, selection in config["selections"].items():
        if selection["mode"] == "selected":
            require(field in catalog.profile.get("multi_select", []) or len(selection["ids"]) == 1,
                    "field only supports one selected entry", field)
            for entry_id in selection["ids"]:
                entry = catalog.get(field, entry_id)
                require(field in config["locked_fields"] or (entry["enabled"] and entry.get("weight", 1) > 0
                        and config["candidate_weights"].get(field, {}).get(entry_id, 1) > 0),
                        "selected candidate is disabled or has zero weight", field)
    for field, values in config["candidate_weights"].items():
        for entry_id in values:
            catalog.get(field, entry_id)
    for key in ("locked_values", "resolved_values"):
        for field, value in config[key].items():
            for entry_id in value["ids"]:
                require(field in COLLECTIONS, "appearance snapshot cannot reference catalog IDs", field)
                catalog.get(field, entry_id)


def generate_prompt(config, catalog=None, *, operation=None):
    """Return a reproducible result; never mutate caller config or write user data.

    operation is None, {type: reroll, field: ...}, or {type: reroll_all}.
    Local rerolls require a previous complete resolved snapshot.
    """
    state = normalize_config(config)
    catalog = catalog if catalog is not None else Catalog.load()
    _validate_references(state, catalog)
    # A whole-character lock also freezes the bound appearance, including
    # fields omitted by probability gates. Outfit remains independently lockable.
    if "character" in state["locked_fields"] and state["binding"]["appearance"] == "follow_character":
        for part in APPEARANCE:
            field = f"appearance.{part}"
            if field not in state["locked_fields"]:
                require(field in state["resolved_values"], "whole-character lock requires appearance snapshots", field)
                state["locked_fields"].append(field)
                state["locked_values"][field] = deepcopy(state["resolved_values"][field])
    adapter = IllustriousXLAdapter(catalog.profile)
    state["seed"] = seed = actual_seed(state["seed"])
    report, values = [], {}
    affected = set(FIELDS)
    if operation is not None:
        require(isinstance(operation, dict), "expected operation object", "operation")
        kind = operation.get("type")
        require(kind in ("reroll", "reroll_all"), "unknown operation", "operation")
        require(set(operation) == ({"type", "field"} if kind == "reroll" else {"type"}), "invalid operation fields", "operation")
        if kind == "reroll":
            target = operation.get("field")
            require(isinstance(target, str) and target in FIELDS, "unknown reroll field", "operation.field")
            require(target not in state["locked_fields"], "cannot reroll a locked field", target)
            require(set(state["resolved_values"]) == set(FIELDS), "local reroll requires complete resolved_values", "resolved_values")
            affected = {target}
            if target == "outfit":
                state["binding"]["outfit"] = "independent"
            if target == "character":
                if state["binding"]["appearance"] == "follow_character":
                    affected.update(f"appearance.{part}" for part in APPEARANCE
                                    if state["selections"].get(f"appearance.{part}", {}).get("mode", "random") == "random")
                if (state["binding"]["outfit"] == "prefer_default"
                        and state["selections"].get("outfit", {}).get("mode", "random") == "random"):
                    affected.add("outfit")
        else:
            affected = set(FIELDS) - set(state["locked_fields"])
        for field in affected - set(state["locked_fields"]):
            counter = state["reroll_counters"].get(field, 0) + 1
            integer(counter, f"reroll_counters.{field}")
            state["reroll_counters"][field] = counter
            state["selections"][field] = {"mode": "random"}
        affected -= set(state["locked_fields"])
    ordered = ("character",) + tuple(f"appearance.{part}" for part in APPEARANCE) + tuple(f for f in COLLECTIONS if f != "character")
    for field in ordered:
        selection = state["selections"].get(field, {"mode": "random"})
        category_weight = state["category_weights"].get(category_of(field), 1)
        field_weight = state["field_weights"].get(field, 1)
        counter = state["reroll_counters"].get(field, 0)
        if field in state["locked_fields"]:
            values[field] = lock_snapshot(state["locked_values"][field])
            zero_candidate = field in COLLECTIONS and any(
                state["candidate_weights"].get(field, {}).get(entry_id, 1) == 0
                or not catalog.get(field, entry_id)["enabled"]
                or catalog.get(field, entry_id).get("weight", 1) == 0
                for entry_id in values[field]["ids"])
            if category_weight * field_weight == 0 or selection["mode"] == "off" or zero_candidate:
                report.append(issue("LOCKED_DISABLED", field, "Locked snapshot preserved; unlock to disable."))
            continue
        if operation and field not in affected:
            values[field] = deepcopy(state["resolved_values"][field])
            continue
        mode = selection["mode"]
        if mode == "off" or category_weight * field_weight == 0:
            values[field] = empty()
            continue
        if mode == "custom":
            values[field] = from_tags(selection["tags"], field, constraints=selection.get("constraints"))
            continue
        if mode == "selected":
            values[field] = from_entries([catalog.get(field, entry_id) for entry_id in selection["ids"]], field, "manual")
            continue
        if not enabled(seed, field, counter, category_weight, field_weight):
            values[field] = empty()
            continue
        character_ids = values.get("character", {}).get("ids", [])
        character = catalog.get("character", character_ids[0]) if character_ids else None
        if field.startswith("appearance."):
            if character and state["binding"]["appearance"] == "follow_character":
                values[field] = from_tags(character["appearance"].get(field.split(".")[1], []), field, "binding", character.get("constraints"))
            else:
                values[field] = empty()
            continue
        overrides = state["candidate_weights"].get(field, {})
        default = character.get("default_outfit") if character and field == "outfit" and state["binding"]["outfit"] == "prefer_default" else None
        bound = catalog.get(field, default) if default else None
        if bound and bound["enabled"] and bound.get("weight", 1) > 0 and overrides.get(default, 1) > 0:
            values[field] = from_entries([bound], field, "binding")
        else:
            picked = weighted_choice(catalog.entries(field), seed, field, counter, overrides)
            values[field] = from_entries([picked], field, "random") if picked else empty("random")
            if picked is None:
                report.append(issue("EMPTY_POOL", field, "No enabled candidates with positive weight."))
    # Detect binding mismatch without claiming Stage 4's semantic rule engine exists.
    ids = values["character"]["ids"]
    if ids and state["binding"]["appearance"] == "follow_character":
        character = catalog.get("character", ids[0])
        for part in APPEARANCE:
            field = f"appearance.{part}"
            if field in state["locked_fields"]:
                if [tag_key(tag["text"]) for tag in values[field]["tags"]] != [tag_key(tag) for tag in character["appearance"].get(part, [])]:
                    report.append(issue("LOCKED_BINDING_MISMATCH", field, "Locked appearance differs from character; preserved."))
    rules = RuleSet.load()
    expected_appearance = {}
    if ids and state["binding"]["appearance"] == "follow_character":
        character = catalog.get("character", ids[0])
        expected_appearance = {f"appearance.{part}": character["appearance"].get(part, []) for part in APPEARANCE}
    checked = validate_records([tag for field in ordered for tag in values[field]["tags"]],
                               mode=state["validation_mode"], decisions=state["repair_decisions"],
                               required_fields=state["required_fields"], rules=rules,
                               known_tags=local_known_tags(catalog, rules),
                               mutable_fields=affected if operation else None, expected_appearance=expected_appearance)
    for field in ordered:
        values[field]["tags"] = [tag for tag in checked.records if tag["field_id"] == field]
    report.extend(checked.report)
    sections = {section: [] for section in adapter.profile["positive_order"]}
    sections["quality"] = adapter.profile["quality"]
    for field in ordered:
        for tag in values[field]["tags"]:
            sections[tag["section"]].append(tag["text"])
    sections["user"] = [state["user_positive"]]
    generated_positive = adapter.serialize_positive(sections)
    generated_negative = adapter.serialize_negative(state["user_negative"])
    for direction, sources in (("positive", [tag for section in adapter.profile["positive_order"] for tag in sections[section]]),
                               ("negative", [*adapter.profile["negative"], state["user_negative"]])):
        seen = set()
        for source in sources:
            for tag in split_prompt(source):
                if tag in seen:
                    report.append({"code": "SERIALIZED_DUPLICATE", "severity": "info", "fields": [f"generated_{direction}"],
                                   "message": "Exact output duplicate deduplicated; structured provenance is preserved.",
                                   "action": "deduplicate_output", "before": tag, "after": tag, "resolved": True, "scope": "generated"})
                seen.add(tag)
    final = {}
    for direction, generated in (("positive", generated_positive), ("negative", generated_negative)):
        override = state["manual_overrides"][direction]
        final[direction] = generated if override is None else override
        if override is not None:
            report.append(issue("MANUAL_OVERRIDE", direction, "Final manual text is preserved; generated changes are available separately."))
        free_text = override if override is not None else state[f"user_{direction}"]
        if free_text:
            raw = validate_prompt_text(free_text, state["model_profile"], False, catalog=catalog, rules=rules)
            for item in raw.report:
                item["origin"] = f"manual_overrides.{direction}" if override is not None else f"user_{direction}"
            report.extend(raw.report)
    for field, snapshot in values.items():
        validate_snapshot(snapshot, field)
    state["resolved_values"] = deepcopy(values)
    metadata = {"engine_version": ENGINE_VERSION, "profile_id": state["model_profile"],
                "profile_digest": catalog.profile_digest, "catalog_digest": catalog.digest,
                "rules_digest": rules.digest,
                "actual_seed": seed, "resolved_values": values, "selections": deepcopy(state["selections"]),
                "reroll_counters": deepcopy(state["reroll_counters"]),
                "affected_fields": sorted(affected), "config": state,
                "character_count": {key: len(value) for key, value in final.items()}}
    return GenerationResult(1, final["positive"], final["negative"], generated_positive, generated_negative,
                            seed, metadata, report)
