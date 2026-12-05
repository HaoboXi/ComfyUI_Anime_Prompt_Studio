from copy import deepcopy
from pathlib import Path
import unittest

from aps.core.schema import ValidationError
from aps.core.storage import read_json
from aps.integration.workflows import build_validation_workflows, native_default


class ImageWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.info = read_json(Path(__file__).parent / "fixtures" / "native_nodes_stage5.json")["object_info"]
        self.checkpoint = self.info["CheckpointLoaderSimple"]["input"]["required"]["ckpt_name"][0][0]
        self.lora = self.info["LoraLoader"]["input"]["required"]["lora_name"][0][0]

    def build(self, info=None):
        return build_validation_workflows(info or self.info, self.checkpoint, self.lora)

    def test_exact_advertised_models_and_defaults(self):
        result = self.build()
        self.assertEqual(result["parameters"]["checkpoint"], self.checkpoint)
        self.assertEqual(result["parameters"]["lora"], self.lora)
        self.assertEqual(result["parameters"]["seed"], 0)
        self.assertEqual(result["parameters"]["width"], 512)
        self.assertEqual(result["parameters"]["scheduler"], "simple")
        self.assertEqual(result["parameters"]["strength_model"], 1)

    def test_reads_defaults_instead_of_hardcoding_sampling(self):
        info = deepcopy(self.info)
        info["KSampler"]["input"]["required"]["steps"][1]["default"] = 12
        info["KSampler"]["input"]["required"]["scheduler"][0] = ["normal", "simple"]
        result = self.build(info)
        self.assertEqual(result["parameters"]["steps"], 12)
        self.assertEqual(result["parameters"]["scheduler"], "normal")

    def test_models_must_be_observed_and_defaults_must_exist(self):
        with self.assertRaises(ValidationError):
            build_validation_workflows(self.info, "guessed.safetensors", self.lora)
        with self.assertRaises(ValidationError):
            build_validation_workflows(self.info, self.checkpoint, "../guessed.safetensors")
        with self.assertRaises(ValueError):
            native_default(self.info, "KSampler", "model")

    def test_same_prompts_and_protected_nodes_across_variants(self):
        result = self.build()
        aps, native = result["aps_api"], result["native_api"]
        for key in result["preserved_node_ids"]:
            self.assertEqual(aps[key], native[key])
        self.assertEqual(native["3"]["inputs"]["text"], result["generation"]["positive"])
        self.assertEqual(native["4"]["inputs"]["text"], result["generation"]["negative"])
        self.assertIn("9", aps)
        self.assertNotIn("9", native)
        self.assertIn("not original fused", result["comparison_scope"])

    def test_reciprocal_canvas_links_and_converted_string_sockets(self):
        result = self.build()
        for key in ("aps_canvas", "native_canvas"):
            workflow = result[key]
            nodes = {node["id"]: node for node in workflow["nodes"]}
            for link_id, source, source_slot, target, target_slot, kind in workflow["links"]:
                self.assertIn(link_id, nodes[source]["outputs"][source_slot]["links"])
                self.assertEqual(nodes[target]["inputs"][target_slot]["link"], link_id)
                self.assertEqual(nodes[source]["outputs"][source_slot]["type"], kind)
            sampler = nodes[6]
            self.assertEqual(sampler["widgets_values"][1], "fixed")
        aps = {node["id"]: node for node in result["aps_canvas"]["nodes"]}
        native = {node["id"]: node for node in result["native_canvas"]["nodes"]}
        self.assertEqual([item["name"] for item in aps[3]["inputs"]], ["clip", "text"])
        self.assertEqual([item["name"] for item in native[3]["inputs"]], ["clip"])
        self.assertEqual(native[3]["widgets_values"], [result["generation"]["positive"]])
