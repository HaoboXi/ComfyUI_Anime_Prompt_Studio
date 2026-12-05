from copy import deepcopy
import unittest

from aps import generate_prompt
from aps.core.catalog import Catalog
from aps.core.resolver import record
from aps.core.rules import RuleSet
from aps.core.schema import ValidationError, normalize_config, validate_entry, validate_record
from aps.core.semantic import validate_records
from aps.core.validator import validate_prompt_text
from aps.core.storage import read_json
from pathlib import Path


def tag(value, field="pose", slot="body", source="random", **properties):
    section = "hands" if "hand" in slot else "body" if field == "pose" else "identity" if field == "character" else field
    result = record(value, field, section, source, slot)
    result.update(properties)
    return result


def conflicts(result):
    return [item for item in result.report if item["code"].endswith("CONFLICT") or item["code"] == "DECLARED_INCOMPATIBILITY"]


class SemanticTests(unittest.TestCase):
    def test_primary_pose_conflict_in_same_scope(self):
        result = validate_records([tag("sitting"), tag("running")])
        self.assertEqual([item["code"] for item in conflicts(result)], ["POSE_CONFLICT"])
        self.assertEqual(len(result.records), 2)

    def test_different_subject_moment_or_slot_does_not_conflict(self):
        for properties in ({"subject_id": "subject_2"}, {"moment_id": "moment_2"}, {"slot": "legs"}):
            with self.subTest(properties=properties):
                self.assertEqual(conflicts(validate_records([tag("sitting"), tag("running", **properties)])), [])

    def test_no_substring_matching_or_false_natural_language_conflict(self):
        records = [tag("sitting"), tag("A painting of a running person")]
        for mode in ("warn", "auto_fix", "manual"):
            result = validate_records(records, mode=mode)
            self.assertEqual(conflicts(result), [])
            self.assertEqual(result.records, records)

    def test_left_and_right_hands_are_independent(self):
        values = [tag("open hand", slot="left_hand"), tag("closed hand", slot="right_hand")]
        self.assertEqual(conflicts(validate_records(values)), [])
        values[1]["slot"] = "left_hand"
        self.assertEqual(conflicts(validate_records(values))[0]["code"], "HAND_ACTION_CONFLICT")

    def test_hand_shape_and_action_can_coexist(self):
        self.assertEqual(conflicts(validate_records([tag("open hand", slot="left_hand"), tag("waving", slot="left_hand")])), [])

    def test_legacy_hand_record_without_side_is_not_inferred(self):
        values = [tag("open hand", slot="hands"), tag("closed hand", slot="hands")]
        for value in values:
            del value["slot"]
        self.assertEqual(conflicts(validate_records(values)), [])

    def test_framing_across_pose_camera_and_composition(self):
        result = validate_records([tag("full body", slot="camera"), tag("extreme close-up", "composition", "composition")])
        self.assertEqual(conflicts(result)[0]["code"], "COMPOSITION_CONFLICT")
        self.assertEqual(conflicts(validate_records([tag("full body", "composition", "composition"), tag("portrait", "composition", "composition")])), [])

    def test_weighted_tag_and_declared_alias_keep_original_syntax(self):
        result = validate_records([tag("(full_body:1.2)", "composition", "composition", "manual"), tag("extreme close-up", "composition", "composition")], mode="auto_fix")
        self.assertEqual([item["text"] for item in result.records], ["(full_body:1.2)"])
        self.assertEqual(conflicts(result)[0]["code"], "COMPOSITION_CONFLICT")

    def test_zero_attention_and_weighted_bound_appearance_not_falsely_repaired(self):
        values = [tag("(sitting:0)"), tag("running")]
        self.assertEqual(conflicts(validate_records(values, mode="auto_fix")), [])
        value = record("(blue hair:1.2)", "appearance.hair_color", "appearance", "manual", "hair_color")
        result = validate_records([value], expected_appearance={"appearance.hair_color": ["blue hair"]})
        self.assertNotIn("BINDING_MISMATCH", [item["code"] for item in result.report])

    def test_decisions_in_warn_mode_are_inactive_not_stale(self):
        values = [tag("sitting"), tag("running")]
        item = conflicts(validate_records(values))[0]
        result = validate_records(values, decisions={item["id"]: item["options"][0]["remove"]})
        self.assertEqual(result.records, values)
        self.assertIn("INACTIVE_REPAIR_DECISION", [issue["code"] for issue in result.report])

    def test_solo_multiple_and_gender_count_rules(self):
        for a, b in (("solo", "2girls"), ("1girl", "2girls"), ("1boy", "3boys")):
            with self.subTest(tags=(a, b)):
                result = validate_records([tag(a, "character", "count"), tag(b, "character", "count")])
                self.assertEqual(conflicts(result)[0]["code"], "PEOPLE_COUNT_CONFLICT")

    def test_mixed_gender_counts_are_not_exclusive(self):
        self.assertEqual(conflicts(validate_records([tag("1girl", "character", "count"), tag("1boy", "character", "count")])), [])

    def test_outfit_layering_is_preserved_without_explicit_group(self):
        for values in (("skirt", "trousers"), ("bikini", "one-piece swimsuit")):
            records = [tag(value, "outfit", "bottom") for value in values]
            result = validate_records(records, mode="auto_fix")
            self.assertEqual(conflicts(result), [])
            self.assertEqual(result.records, records)

    def test_explicit_outfit_group_is_checked(self):
        records = [tag(value, "outfit", "base_layer", exclusive_group="outfit_base") for value in ("bikini", "one-piece swimsuit")]
        result = validate_records(records, mode="auto_fix")
        self.assertEqual(len(result.records), 1)
        self.assertEqual(conflicts(result)[0]["code"], "OUTFIT_CONFLICT")

    def test_custom_exclusive_group_and_incompatibility(self):
        values = [tag("cape", "outfit", "accessories", exclusive_group="cloak_slot"), tag("poncho", "outfit", "accessories", exclusive_group="cloak_slot")]
        self.assertEqual(conflicts(validate_records(values))[0]["code"], "DECLARED_EXCLUSIVE_CONFLICT")
        values = [tag("custom_a", incompatible_with=["custom_b"]), tag("custom_b")]
        self.assertEqual(conflicts(validate_records(values))[0]["code"], "DECLARED_INCOMPATIBILITY")

    def test_expression_gaze_scope(self):
        values = [tag("closed eyes", "expression", "expression", "manual"), tag("looking at viewer", "gaze", "gaze")]
        result = validate_records(values, mode="auto_fix")
        self.assertEqual(result.records, values)  # facing/viewer intent can be legitimate
        self.assertEqual(conflicts(result)[0]["code"], "EXPRESSION_GAZE_CONFLICT")
        self.assertFalse(conflicts(result)[0]["auto_fix_allowed"])
        self.assertFalse(conflicts(result)[0]["resolved"])
        values[1]["subject_id"] = "subject_2"
        self.assertEqual(conflicts(validate_records(values)), [])

    def test_lock_has_priority_over_manual_and_numeric_priority(self):
        values = [tag("sitting", locked=True), tag("running", source="manual", priority=1000)]
        result = validate_records(values, mode="auto_fix")
        self.assertEqual(result.records, [values[0]])
        self.assertTrue(conflicts(result)[0]["resolved"])

    def test_manual_has_priority_over_random_rule_priority(self):
        values = [tag("sitting", source="manual"), tag("running", priority=1000)]
        self.assertEqual(validate_records(values, mode="auto_fix").records, [values[0]])

    def test_numeric_priority_breaks_tie_after_source(self):
        values = [tag("sitting", priority=1), tag("running", priority=2)]
        self.assertEqual(validate_records(values, mode="auto_fix").records, [values[1]])

    def test_two_manual_or_two_locked_conflicts_remain_unresolved(self):
        for properties in ({"source": "manual"}, {"locked": True}):
            values = [tag("sitting", **properties), tag("running", **properties)]
            result = validate_records(values, mode="auto_fix")
            self.assertEqual(result.records, values)
            self.assertFalse(conflicts(result)[0]["resolved"])

    def test_explicit_manual_choice_and_locked_target_rejection(self):
        values = [tag("sitting", source="manual"), tag("running", source="manual")]
        item = conflicts(validate_records(values))[0]
        selected = item["options"][0]["remove"]
        result = validate_records(values, mode="manual", decisions={item["id"]: selected})
        self.assertEqual([value["text"] for value in result.records], ["running"])
        self.assertTrue(conflicts(result)[0]["resolved"])
        values[0]["locked"] = True
        locked = conflicts(validate_records(values))[0]
        target = locked["records"][0]["id"]
        with self.assertRaisesRegex(ValidationError, "locked/frozen"):
            validate_records(values, mode="manual", decisions={locked["id"]: [target]})

    def test_stale_decisions_are_ignored_and_reported(self):
        result = validate_records([tag("sitting")], mode="manual", decisions={"issue_old": ["tag_old"]})
        self.assertEqual(result.report[0]["code"], "STALE_REPAIR_DECISION")
        self.assertEqual(len(result.records), 1)

    def test_local_repair_cannot_change_frozen_fields(self):
        values = [tag("full body", "pose", "camera", "manual"), tag("extreme close-up", "composition", "composition")]
        result = validate_records(values, mode="auto_fix", mutable_fields={"pose"})
        self.assertEqual(result.records, [values[1]])

    def test_requires_and_required_fields_never_invent_tags(self):
        value = tag("holding umbrella", requires=["umbrella"], locked=True)
        result = validate_records([value], mode="auto_fix", required_fields=["scene"])
        self.assertEqual(result.records, [value])
        self.assertEqual({item["code"] for item in result.report}, {"MISSING_REQUIREMENT", "MISSING_REQUIRED_FIELD"})
        self.assertFalse(any(item["resolved"] for item in result.report))
        satisfied = validate_records([value, tag("umbrella", "scene", "scene")])
        self.assertNotIn("MISSING_REQUIREMENT", [item["code"] for item in satisfied.report])

    def test_unknown_tags_never_removed(self):
        values = [tag("legitimate_custom_tag", source="manual")]
        result = validate_records(values, mode="auto_fix", known_tags={"sitting"})
        self.assertEqual(result.records, values)
        self.assertEqual(result.report[0]["code"], "UNKNOWN_TAG")
        self.assertEqual(result.report[0]["severity"], "info")

    def test_duplicates_do_not_delete_locked_records(self):
        values = [tag("sitting", locked=True), tag("sitting", locked=True)]
        result = validate_records(values, mode="auto_fix")
        self.assertEqual(result.records, values)
        self.assertFalse(result.report[0]["resolved"])
        result = validate_records([tag("sitting"), tag("sitting")], mode="auto_fix")
        self.assertEqual(len(result.records), 1)
        self.assertTrue(result.report[0]["resolved"])

    def test_raw_semantics_only_advisory_even_with_auto_fix(self):
        value = "solo, 2girls, sitting, running, full body, extreme close-up"
        result = validate_prompt_text(value, auto_fix=True)
        self.assertEqual(result.text, value)
        self.assertIn("POTENTIAL_CONFLICT", [item["code"] for item in result.report])
        self.assertFalse(any(item["resolved"] for item in result.report))

    def test_report_bound_is_explicit_and_preserves_unprocessed_content(self):
        values = [tag(f"unknown_{i}") for i in range(300)]
        result = validate_records(values, mode="auto_fix", known_tags=set())
        self.assertEqual(result.records, values)
        self.assertEqual(result.report[-1]["code"], "REPORT_LIMIT")
        self.assertLessEqual(len(result.report), 257)

    def test_invalid_rule_data_and_record_declarations(self):
        data = RuleSet.load().data
        for change in (lambda d: d.update(schema_version=2),
                       lambda d: d["exclusive_groups"][0]["selector"].update(fields=["missing_field"]),
                       lambda d: d["exclusive_groups"].append(deepcopy(d["exclusive_groups"][0]))):
            invalid = deepcopy(data); change(invalid)
            with self.assertRaises(ValidationError):
                RuleSet(invalid)
        with self.assertRaises(ValidationError):
            validate_record(tag("x", priority=True))
        entry = Catalog.load().entries("pose")[0]
        entry["constraints"] = {"not_present": {"exclusive_group": "primary"}}
        with self.assertRaisesRegex(ValidationError, "missing tag"):
            validate_entry(entry, "pose")

    def test_modes_and_constraints_are_validated(self):
        for mode in ("warn", "auto_fix", "manual"):
            self.assertEqual(normalize_config({"validation_mode": mode})["validation_mode"], mode)
        with self.assertRaises(ValidationError):
            normalize_config({"repair_decisions": {"../escape": ["tag_ok"]}})
        with self.assertRaises(ValidationError):
            validate_records([], decisions=[])

    def test_authored_regression_matrix(self):
        path = Path(__file__).resolve().parent / "fixtures" / "semantic_cases.json"
        for case in read_json(path)["cases"]:
            with self.subTest(case=case["id"]):
                options = deepcopy(case.get("options", {}))
                if "known_tags" in options:
                    options["known_tags"] = set(options["known_tags"])
                result = validate_records(case["records"], **options)
                self.assertEqual({item["code"] for item in result.report}, set(case["expected_codes"]))


class EngineSemanticTests(unittest.TestCase):
    def test_engine_warn_auto_and_manual_replay(self):
        config = {"seed": 42, "selections": {"pose": {"mode": "custom", "tags": ["sitting", "running"]}}}
        warned = generate_prompt(config)
        issue = next(item for item in warned.report if item["code"] == "POSE_CONFLICT")
        self.assertIn("sitting, running", warned.positive)
        automatic = generate_prompt({**config, "validation_mode": "auto_fix"})
        self.assertIn("sitting, running", automatic.positive)  # equally manual -> keep
        manual = generate_prompt({**config, "validation_mode": "manual", "repair_decisions": {issue["id"]: issue["options"][1]["remove"]}})
        self.assertIn("sitting", manual.positive)
        self.assertNotIn("running", manual.positive)
        self.assertEqual(manual.to_dict(), generate_prompt(manual.metadata["config"]).to_dict())

    def test_declared_priority_applies_to_custom_tags(self):
        config = {"validation_mode": "auto_fix", "selections": {"pose": {"mode": "custom", "tags": ["sitting", "running"],
                  "constraints": {"sitting": {"priority": 20}, "running": {"priority": 10}}}}}
        result = generate_prompt(config)
        self.assertNotIn("running", result.positive)
        self.assertIn("sitting", result.positive)
        self.assertTrue(next(item for item in result.report if item["code"] == "POSE_CONFLICT")["resolved"])

    def test_locked_conflict_and_binding_override_are_preserved(self):
        initial = generate_prompt({"selections": {"pose": {"mode": "custom", "tags": ["sitting", "running"]},
                                  "appearance.hair_color": {"mode": "custom", "tags": ["purple hair"]}}})
        state = initial.metadata["config"]
        state.update(validation_mode="auto_fix", locked_fields=["pose"], locked_values={"pose": state["resolved_values"]["pose"]})
        result = generate_prompt(state)
        self.assertIn("sitting, running", result.positive)
        self.assertIn("purple hair", result.positive)
        self.assertIn("BINDING_MISMATCH", [item["code"] for item in result.report])

    def test_local_reroll_repairs_only_new_field(self):
        base = Catalog.load()
        entries = {key: base.entries(key) for key in base._entries}
        entries["expression"].append({"schema_version": 1, "id": "test_closed_eyes", "name": "Closed Eyes", "enabled": True, "tags": ["closed eyes"]})
        catalog = Catalog(entries, base.profile)
        weights = {entry["id"]: int(entry["id"] == "test_closed_eyes") for entry in entries["expression"]}
        initial = generate_prompt({"validation_mode": "auto_fix", "selections": {"expression": {"mode": "custom", "tags": ["smile"]}, "gaze": {"mode": "custom", "tags": ["looking at viewer"]}}, "candidate_weights": {"expression": weights}}, catalog)
        rerolled = generate_prompt(initial.metadata["config"], catalog, operation={"type": "reroll", "field": "expression"})
        for field, value in initial.metadata["resolved_values"].items():
            if field != "expression":
                self.assertEqual(value, rerolled.metadata["resolved_values"][field])
        self.assertEqual([tag["text"] for tag in rerolled.metadata["resolved_values"]["expression"]["tags"]], ["closed eyes"])
        self.assertFalse(next(item for item in rerolled.report if item["code"] == "EXPRESSION_GAZE_CONFLICT")["resolved"])

    def test_manual_final_override_is_never_semantically_rewritten(self):
        value = "solo, 2girls, sitting, running"
        result = generate_prompt({"validation_mode": "auto_fix", "manual_overrides": {"positive": value}})
        self.assertEqual(result.positive, value)
        self.assertTrue(any(item["code"] == "POTENTIAL_CONFLICT" and item["origin"] == "manual_overrides.positive" for item in result.report))
