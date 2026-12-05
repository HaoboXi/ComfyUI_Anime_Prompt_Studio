import copy
import unittest

from aps import generate_prompt
from aps.config import FIELDS
from aps.core.catalog import Catalog
from aps.core.schema import ValidationError
from aps.core.serializer import split_prompt


class EngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = Catalog.load()

    def generate(self, config=None, **kwargs):
        return generate_prompt({"seed": 42} if config is None else config, self.catalog, **kwargs)

    def test_default_generates_without_model(self):
        result = self.generate()
        self.assertTrue(result.positive.startswith("masterpiece, best quality, 1"))
        self.assertEqual(result.negative, "worst quality, low quality")
        self.assertEqual(set(result.metadata["resolved_values"]), set(FIELDS))
        self.assertNotIn("token_count", result.metadata)
        self.assertEqual(result.metadata["character_count"]["positive"], len(result.positive))

    def test_identical_configuration_identical_complete_result(self):
        self.assertEqual(self.generate().to_dict(), self.generate().to_dict())

    def test_different_seed_set_varies(self):
        self.assertGreater(len({self.generate({"seed": i}).positive for i in range(20)}), 10)

    def test_auto_seed_replays_complete_result(self):
        result = self.generate({"seed": -1})
        self.assertGreaterEqual(result.actual_seed, 0)
        self.assertEqual(result.to_dict(), self.generate(result.metadata["config"]).to_dict())

    def test_inputs_and_catalog_are_not_mutated(self):
        state = {"seed": 7, "selections": {"pose": {"mode": "custom", "tags": ["standing"]}}}
        original = copy.deepcopy(state)
        self.generate(state)
        self.assertEqual(original, state)
        entries = self.catalog.entries("character")
        entries[0]["appearance"]["hair_color"].append("bad data")
        self.assertNotIn("bad data", self.catalog.entries("character")[0]["appearance"]["hair_color"])

    def test_local_reroll_preserves_every_other_field(self):
        baseline = self.generate()
        state = baseline.metadata["config"]
        for _ in range(15):
            result = self.generate(state, operation={"type": "reroll", "field": "expression"})
            for field in FIELDS:
                if field != "expression":
                    self.assertEqual(baseline.metadata["resolved_values"][field], result.metadata["resolved_values"][field])
            self.assertEqual(result.metadata["affected_fields"], ["expression"])
            state = result.metadata["config"]

    def test_local_reroll_requires_complete_snapshot(self):
        with self.assertRaisesRegex(ValidationError, "complete resolved_values"):
            self.generate(operation={"type": "reroll", "field": "expression"})

    def test_local_reroll_switches_manual_expression_to_random(self):
        baseline = self.generate({"seed": 42, "selections": {"expression": {"mode": "selected", "ids": ["calm"]}}})
        state = baseline.metadata["config"]
        expressions = set()
        for _ in range(20):
            result = self.generate(state, operation={"type": "reroll", "field": "expression"})
            expressions.add(tuple(result.metadata["resolved_values"]["expression"]["ids"]))
            state = result.metadata["config"]
        self.assertGreater(len(expressions), 1)

    def test_lock_snapshots_preserve_global_reroll_and_zero(self):
        baseline = self.generate()
        state = baseline.metadata["config"]
        state["locked_fields"] = ["character", "outfit", "pose", "appearance.hair_color"]
        state["locked_values"] = {field: copy.deepcopy(state["resolved_values"][field]) for field in state["locked_fields"]}
        state["category_weights"]["character"] = 0
        for i in range(10):
            state["seed"] = i
            result = self.generate(state, operation={"type": "reroll_all"})
            for field in state["locked_fields"]:
                actual = result.metadata["resolved_values"][field]
                self.assertEqual(actual["ids"], baseline.metadata["resolved_values"][field]["ids"])
                self.assertEqual([r["text"] for r in actual["tags"]], [r["text"] for r in baseline.metadata["resolved_values"][field]["tags"]])
                self.assertTrue(all(r["locked"] for r in actual["tags"]))
            self.assertIn("LOCKED_DISABLED", [issue["code"] for issue in result.report])

    def test_missing_lock_snapshot_is_error(self):
        with self.assertRaisesRegex(ValidationError, "requires a snapshot"):
            self.generate({"locked_fields": ["pose"]})

    def test_locked_manual_candidate_survives_zero_weight(self):
        state = self.generate({"selections": {"expression": {"mode": "selected", "ids": ["calm"]}}}).metadata["config"]
        state["locked_fields"] = ["expression"]
        state["locked_values"] = {"expression": state["resolved_values"]["expression"]}
        state["candidate_weights"] = {"expression": {"calm": 0}}
        result = self.generate(state)
        self.assertEqual(result.metadata["resolved_values"]["expression"]["ids"], ["calm"])
        self.assertIn("LOCKED_DISABLED", [item["code"] for item in result.report])

    def test_whole_character_lock_freezes_probability_gated_appearance(self):
        state = self.generate({"seed": 42, "field_weights": {"appearance.hair_color": 0.5}}).metadata["config"]
        state["locked_fields"] = ["character"]
        state["locked_values"] = {"character": state["resolved_values"]["character"]}
        baseline = copy.deepcopy(state["resolved_values"])
        for seed in range(20):
            state["seed"] = seed
            result = self.generate(state, operation={"type": "reroll_all"})
            for field in ("character", "appearance.hair_color", "appearance.eye_color", "appearance.hair_style"):
                self.assertEqual([x["text"] for x in result.metadata["resolved_values"][field]["tags"]],
                                 [x["text"] for x in baseline[field]["tags"]])

    def test_character_reroll_only_changes_declared_dependencies(self):
        state = self.generate().metadata["config"]
        result = self.generate(state, operation={"type": "reroll", "field": "character"})
        affected = {"character", "outfit", "appearance.hair_color", "appearance.eye_color", "appearance.hair_style"}
        self.assertEqual(set(result.metadata["affected_fields"]), affected)
        for field in set(FIELDS) - affected:
            self.assertEqual(state["resolved_values"][field], result.metadata["resolved_values"][field])
        replay = self.generate(result.metadata["config"])
        self.assertEqual(result.positive, replay.positive)
        self.assertEqual(result.negative, replay.negative)

    def test_locked_field_cannot_be_rerolled(self):
        state = self.generate().metadata["config"]
        state["locked_fields"] = ["pose"]
        state["locked_values"] = {"pose": state["resolved_values"]["pose"]}
        with self.assertRaisesRegex(ValidationError, "locked field"):
            self.generate(state, operation={"type": "reroll", "field": "pose"})

    def test_zero_category_and_field_disable_manual_and_random(self):
        for weights in ({"category_weights": {"expression": 0}}, {"field_weights": {"expression": 0}}):
            for selection in ({"mode": "random"}, {"mode": "selected", "ids": ["calm"]}):
                result = self.generate({**weights, "selections": {"expression": selection}})
                self.assertEqual(result.metadata["resolved_values"]["expression"]["tags"], [])

    def test_zero_candidate_excludes_and_all_zero_reports(self):
        weights = {entry["id"]: 0 for entry in self.catalog.entries("expression")}
        result = self.generate({"candidate_weights": {"expression": weights}})
        self.assertEqual(result.metadata["resolved_values"]["expression"]["ids"], [])
        self.assertIn("EMPTY_POOL", [x["code"] for x in result.report])
        for seed in range(30):
            result = self.generate({"seed": seed, "candidate_weights": {"expression": {"calm": 0}}})
            self.assertNotIn("calm", result.metadata["resolved_values"]["expression"]["ids"])

    def test_zero_manual_candidate_is_error(self):
        with self.assertRaisesRegex(ValidationError, "zero weight"):
            self.generate({"selections": {"expression": {"mode": "selected", "ids": ["calm"]}},
                           "candidate_weights": {"expression": {"calm": 0}}})

    def test_character_appearance_and_outfit_binding(self):
        result = self.generate({"selections": {"character": {"mode": "selected", "ids": ["original_blue_traveler"]}}})
        values = result.metadata["resolved_values"]
        self.assertEqual(values["outfit"]["ids"], ["travel_cape"])
        self.assertEqual([x["text"] for x in values["appearance.hair_color"]["tags"]], ["blue hair"])
        self.assertEqual(values["appearance.hair_color"]["source"], "binding")

    def test_zero_outfit_candidate_overrides_default_binding(self):
        result = self.generate({"selections": {"character": {"mode": "selected", "ids": ["original_blue_traveler"]}},
                               "candidate_weights": {"outfit": {"travel_cape": 0}}})
        self.assertNotIn("travel_cape", result.metadata["resolved_values"]["outfit"]["ids"])

    def test_outfit_reroll_can_leave_character_default(self):
        state = self.generate().metadata["config"]
        outfits = set()
        for _ in range(20):
            result = self.generate(state, operation={"type": "reroll", "field": "outfit"})
            outfits.add(tuple(result.metadata["resolved_values"]["outfit"]["ids"]))
            state = result.metadata["config"]
        self.assertGreater(len(outfits), 1)

    def test_locked_appearance_conflict_reports_without_deletion(self):
        state = self.generate({"selections": {"appearance.hair_color": {"mode": "custom", "tags": ["purple hair"]}}}).metadata["config"]
        state["locked_fields"] = ["appearance.hair_color"]
        state["locked_values"] = {"appearance.hair_color": state["resolved_values"]["appearance.hair_color"]}
        result = self.generate(state)
        self.assertIn("purple hair", result.positive)
        self.assertIn("LOCKED_BINDING_MISMATCH", [x["code"] for x in result.report])

    def test_manual_appearance_wins_over_binding(self):
        result = self.generate({"selections": {"appearance.hair_color": {"mode": "custom", "tags": ["pink hair"]}}})
        self.assertIn("pink hair", result.positive)
        self.assertEqual(result.metadata["resolved_values"]["appearance.hair_color"]["source"], "manual")

    def test_custom_user_content_and_negative_are_independent(self):
        content = r"(blue_hair:1.2), heroine_\(original\), A quiet scene with warm colors"
        result = self.generate({"user_positive": content, "user_negative": "blue hair, watermark"})
        self.assertIn(content, result.positive)
        self.assertTrue(result.negative.endswith("blue hair, watermark"))
        self.assertNotIn("watermark", result.positive)

    def test_final_manual_overrides_survive_reroll_and_empty_string(self):
        state = self.generate({"manual_overrides": {"positive": "My final prompt", "negative": ""}}).metadata["config"]
        result = self.generate(state, operation={"type": "reroll", "field": "expression"})
        replay = self.generate(result.metadata["config"])
        self.assertEqual(result.positive, "My final prompt")
        self.assertEqual(replay.positive, result.positive)
        self.assertEqual(replay.negative, "")
        self.assertTrue(result.generated_positive.startswith("masterpiece"))

    def test_final_prompt_has_no_exact_duplicates(self):
        result = self.generate({"user_positive": "masterpiece, standing, standing"})
        tags = split_prompt(result.positive)
        self.assertEqual(len(tags), len(set(tags)))

    def test_output_order_is_profile_controlled(self):
        profile = self.catalog.profile
        profile["positive_order"] = list(reversed(profile["positive_order"]))
        catalog = Catalog({category: self.catalog.entries(category) for category in self.catalog._entries}, profile)
        result = generate_prompt({"user_positive": "custom first"}, catalog)
        self.assertTrue(result.positive.startswith("custom first"))
        self.assertTrue(result.positive.endswith("masterpiece, best quality"))

    def test_multiple_selection_only_for_declared_fields(self):
        result = self.generate({"selections": {"style": {"mode": "selected", "ids": ["clean_linework", "soft_painting"]}}})
        self.assertIn("lineart", result.positive)
        self.assertIn("painterly", result.positive)
        with self.assertRaisesRegex(ValidationError, "one selected"):
            self.generate({"selections": {"pose": {"mode": "selected", "ids": ["sitting_bench", "walking_forward"]}}})

    def test_empty_catalog_is_safe(self):
        result = generate_prompt({}, Catalog({}, self.catalog.profile))
        self.assertEqual(result.positive, "masterpiece, best quality")
        self.assertEqual(len([x for x in result.report if x["code"] == "EMPTY_POOL"]), 9)

    def test_unknown_ids_and_versions_fail(self):
        for state in ({"schema_version": 2}, {"model_profile": "pony"},
                      {"selections": {"pose": {"mode": "selected", "ids": ["missing_pose"]}}}):
            with self.subTest(state=state), self.assertRaises(ValidationError):
                self.generate(state)

    def test_counter_overflow_is_rejected(self):
        state = self.generate().metadata["config"]
        state["reroll_counters"]["expression"] = 2**53 - 1
        with self.assertRaisesRegex(ValidationError, "integer outside"):
            self.generate(state, operation={"type": "reroll", "field": "expression"})
