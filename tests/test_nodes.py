import json
import math
from pathlib import Path
import unittest
from unittest.mock import patch

import aps
from aps import generate_prompt
from aps.core.schema import ValidationError
from aps.core.storage import read_json
from aps.nodes import APSPromptComposer, APSPromptMerge, APSPromptValidator, parse_composer_config


class NodeTests(unittest.TestCase):
    def test_registration_and_plain_string_contracts(self):
        expected = {"APSPromptComposer": 4, "APSPromptValidator": 2, "APSPromptMerge": 1}
        self.assertEqual(set(aps.NODE_CLASS_MAPPINGS), set(expected))
        self.assertEqual(set(aps.NODE_DISPLAY_NAME_MAPPINGS), set(expected))
        for key, count in expected.items():
            cls = aps.NODE_CLASS_MAPPINGS[key]
            self.assertEqual(cls.RETURN_TYPES, ("STRING",) * count)
            self.assertTrue(callable(getattr(cls(), cls.FUNCTION)))
            self.assertEqual(cls.CATEGORY, "Anime Prompt Studio")

    def test_composer_equals_standalone_core(self):
        state = {"seed": 999, "model_profile": "pony", "user_positive": "custom note"}
        config = parse_composer_config("illustrious_xl", 42, json.dumps(state))
        core = generate_prompt(config)
        output = APSPromptComposer().compose("illustrious_xl", 42, json.dumps(state))
        self.assertTrue(all(isinstance(value, str) for value in output))
        self.assertEqual(output[:2], (core.positive, core.negative))
        self.assertEqual(json.loads(output[2]), core.report)
        self.assertEqual(json.loads(output[3]), core.metadata)

    def test_default_widgets_work_without_panel(self):
        inputs = APSPromptComposer.INPUT_TYPES()["required"]
        self.assertFalse(inputs["seed"][1]["control_after_generate"])
        self.assertFalse(inputs["config_json"][1]["dynamicPrompts"])
        output = APSPromptComposer().compose("illustrious_xl", inputs["seed"][1]["default"], inputs["config_json"][1]["default"])
        self.assertTrue(output[0])

    def test_bad_json_type_duplicate_keys_and_body_size(self):
        for value in ('{"seed":', "[]", '{"seed":1,"seed":2}', '{"x":NaN}', " " * (256 * 1024 + 1), None):
            with self.subTest(value=str(value)[:40]), self.assertRaises(ValidationError):
                APSPromptComposer().compose("illustrious_xl", 42, value)

    def test_preflight_reports_errors(self):
        self.assertIs(APSPromptComposer.VALIDATE_INPUTS("illustrious_xl", 42, "{}"), True)
        self.assertIsInstance(APSPromptComposer.VALIDATE_INPUTS("illustrious_xl", 42, "[]"), str)
        self.assertIsInstance(APSPromptComposer.VALIDATE_INPUTS("pony", 42, "{}"), str)
        self.assertIsInstance(APSPromptComposer.VALIDATE_INPUTS("illustrious_xl", True, "{}"), str)

    def test_random_seed_is_uncached_and_metadata_replays(self):
        self.assertTrue(math.isnan(APSPromptComposer.IS_CHANGED("illustrious_xl", -1, "{}")))
        first = APSPromptComposer().compose("illustrious_xl", -1, "{}")
        metadata = json.loads(first[3])
        second = APSPromptComposer().compose("illustrious_xl", metadata["actual_seed"], json.dumps(metadata["config"]))
        self.assertEqual(first, second)

    def test_fixed_cache_fingerprint_tracks_catalog_and_profile(self):
        baseline = APSPromptComposer.IS_CHANGED("illustrious_xl", 42, "{}")
        self.assertEqual(baseline, APSPromptComposer.IS_CHANGED("illustrious_xl", 42, "{}"))
        with patch("aps.nodes.Catalog.load") as load:
            load.return_value.digest = "changed_catalog"
            load.return_value.profile_digest = "changed_profile"
            self.assertNotEqual(baseline, APSPromptComposer.IS_CHANGED("illustrious_xl", 42, "{}"))

    def test_three_nodes_chain_without_any_host_modules(self):
        positive = APSPromptComposer().compose("illustrious_xl", 42, "{}")[0]
        checked, report = APSPromptValidator().validate(positive, "illustrious_xl", True)
        result, = APSPromptMerge().merge(checked, "masterpiece, custom note", "deduplicate")
        self.assertTrue(result.endswith("custom note"))
        self.assertEqual(result.count("masterpiece"), 1)
        self.assertIn("VALIDATION_SCOPE", [item["code"] for item in json.loads(report)])

    def test_example_workflow_reciprocal_links_and_native_clip_inputs(self):
        path = Path(__file__).resolve().parents[1] / "examples" / "APS_Illustrious_Minimal.json"
        workflow = read_json(path)
        nodes = {node["id"]: node for node in workflow["nodes"]}
        for node in nodes.values():
            for index, output in enumerate(node["outputs"]):
                self.assertEqual(output["slot_index"], index)
                self.assertIs(type(output["slot_index"]), int)
        for link_id, source, source_slot, target, target_slot, kind in workflow["links"]:
            self.assertEqual(kind, "STRING")
            self.assertIn(link_id, nodes[source]["outputs"][source_slot]["links"])
            self.assertEqual(nodes[target]["inputs"][target_slot]["link"], link_id)
            expected_input = "STRING" if nodes[target]["type"] == "CLIPTextEncode" else "*"
            self.assertEqual(nodes[target]["inputs"][target_slot]["type"], expected_input)
        composer = next(node for node in nodes.values() if node["type"] == "APSPromptComposer")
        clips = [node for node in nodes.values() if node["type"] == "CLIPTextEncode"]
        self.assertEqual(len(clips), 2)
        text_links = {node["inputs"][0]["link"] for node in clips}
        actual = {(source_slot, target) for link_id, source, source_slot, target, _, _ in workflow["links"]
                  if source == composer["id"] and link_id in text_links}
        self.assertEqual({slot for slot, _ in actual}, {0, 1})
        self.assertTrue(all(node["inputs"][1]["link"] is None for node in clips))
