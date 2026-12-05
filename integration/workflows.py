"""Build fresh image validation workflows from observed native node defaults."""

from copy import deepcopy
import json

from ..core.engine import generate_prompt
from ..core.schema import require

PRIMITIVES = {"STRING", "INT", "FLOAT", "BOOLEAN"}
POSITIONS = {"1": [20, 20], "2": [450, 20], "3": [900, 20], "4": [900, 280],
             "5": [450, 270], "6": [1370, 20], "7": [1770, 20], "8": [2070, 20],
             "9": [20, 270], "10": [900, 550], "11": [1370, 550], "12": [1770, 550]}


def native_default(info, node_type, name):
    descriptor = info[node_type]["input"]["required"][name]
    options = descriptor[1] if len(descriptor) > 1 else {}
    if "default" in options:
        return deepcopy(options["default"])
    if isinstance(descriptor[0], list) and descriptor[0]:
        return deepcopy(descriptor[0][0])
    raise ValueError(f"No native default for {node_type}.{name}")


def is_link(value, prompt):
    return isinstance(value, list) and len(value) == 2 and isinstance(value[0], str) and value[0] in prompt and type(value[1]) is int


def canvas_workflow(prompt, info, title):
    """Serialize native widgets, converted STRING ports and reciprocal links."""
    nodes, links = {}, []
    for node_id, entry in prompt.items():
        definition = info[entry["class_type"]]
        required = definition["input"]["required"]
        order = definition.get("input_order", {}).get("required", list(required))
        inputs, converted, widgets = [], [], []
        for name in order:
            descriptor = required[name]
            kind, options = descriptor[0], descriptor[1] if len(descriptor) > 1 else {}
            value = entry["inputs"][name]
            primitive = isinstance(kind, list) or kind in PRIMITIVES
            if primitive:
                widgets.append((options.get("default", "" if kind == "STRING" else 0)) if is_link(value, prompt) else value)
                if kind == "INT" and name in ("seed", "noise_seed") and options.get("control_after_generate", True):
                    widgets.append("fixed")
                if is_link(value, prompt):
                    converted.append({"name": name, "type": kind, "link": None, "widget": {"name": name}})
            else:
                inputs.append({"name": name, "type": kind, "link": None})
        inputs.extend(converted)
        outputs = [{"name": name, "type": kind, "links": [], "slot_index": index}
                   for index, (name, kind) in enumerate(zip(definition.get("output_name", definition["output"]), definition["output"]))]
        nodes[node_id] = {"id": int(node_id), "type": entry["class_type"], "pos": POSITIONS.get(node_id, [20, 900]),
                          "size": [390, 260], "flags": {}, "order": int(node_id) - 1, "mode": 0,
                          "inputs": inputs, "outputs": outputs, "properties": {"Node name for S&R": entry["class_type"]}, "widgets_values": widgets}
    for target, entry in prompt.items():
        for name, value in entry["inputs"].items():
            if not is_link(value, prompt):
                continue
            source, source_slot = value
            target_slot = next(index for index, item in enumerate(nodes[target]["inputs"]) if item["name"] == name)
            link_id = len(links) + 1
            kind = nodes[source]["outputs"][source_slot]["type"]
            links.append([link_id, int(source), source_slot, int(target), target_slot, kind])
            nodes[source]["outputs"][source_slot]["links"].append(link_id)
            nodes[target]["inputs"][target_slot]["link"] = link_id
    return {"last_node_id": max(int(node_id) for node_id in nodes), "last_link_id": len(links), "nodes": list(nodes.values()),
            "links": links, "groups": [], "config": {}, "extra": {"aps_validation": title, "ds": {"scale": 0.6, "offset": [20, 20]}}, "version": 0.4}


def build_validation_workflows(info, checkpoint, lora):
    for name in ("CheckpointLoaderSimple", "LoraLoader", "CLIPTextEncode", "EmptyLatentImage", "KSampler", "VAEDecode", "SaveImage"):
        require(name in info, f"native node unavailable: {name}")
    require(checkpoint in info["CheckpointLoaderSimple"]["input"]["required"]["ckpt_name"][0], "checkpoint not advertised by ComfyUI", "checkpoint")
    require(lora in info["LoraLoader"]["input"]["required"]["lora_name"][0], "LoRA not advertised by ComfyUI", "lora")
    sampler = {name: native_default(info, "KSampler", name) for name in ("seed", "steps", "cfg", "sampler_name", "scheduler", "denoise")}
    latent = {name: native_default(info, "EmptyLatentImage", name) for name in ("width", "height", "batch_size")}
    strengths = {name: native_default(info, "LoraLoader", name) for name in ("strength_model", "strength_clip")}
    config = {"seed": sampler["seed"], "model_profile": "illustrious_xl", "validation_mode": "warn",
              "selections": {field: {"mode": "selected", "ids": [entry_id]} for field, entry_id in {
                  "character": "original_blue_traveler", "outfit": "travel_cape", "pose": "sitting_bench", "expression": "gentle_smile",
                  "gaze": "gaze_viewer", "scene": "garden_path", "composition": "full_body_view", "lighting": "soft_daylight", "style": "clean_linework"}.items()},
              "user_positive": "adult woman, fully clothed", "user_negative": "text, watermark"}
    generated = generate_prompt(config)
    # Use the actual registered Composer metadata without importing the host.
    require("APSPromptComposer" in info, "APS must be loaded in the validation instance")
    aps = {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": checkpoint}},
        "2": {"class_type": "LoraLoader", "inputs": {"model": ["1", 0], "clip": ["1", 1], "lora_name": lora, **strengths}},
        "3": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 1], "text": ["9", 0]}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 1], "text": ["9", 1]}},
        "5": {"class_type": "EmptyLatentImage", "inputs": latent},
        "6": {"class_type": "KSampler", "inputs": {"model": ["2", 0], "positive": ["3", 0], "negative": ["4", 0], "latent_image": ["5", 0], **sampler}},
        "7": {"class_type": "VAEDecode", "inputs": {"samples": ["6", 0], "vae": ["1", 2]}},
        "8": {"class_type": "SaveImage", "inputs": {"images": ["7", 0], "filename_prefix": "aps"}},
        "9": {"class_type": "APSPromptComposer", "inputs": {"model_profile": "illustrious_xl", "seed": generated.actual_seed,
                                                                  "config_json": json.dumps(generated.metadata["config"], ensure_ascii=False)}},
        "10": {"class_type": "PreviewAny", "inputs": {"source": ["9", 0]}},
        "11": {"class_type": "PreviewAny", "inputs": {"source": ["9", 1]}},
        "12": {"class_type": "PreviewAny", "inputs": {"source": ["9", 3]}},
    }
    native = deepcopy(aps)
    del native["9"]
    native["3"]["inputs"]["text"] = native["10"]["inputs"]["source"] = generated.positive
    native["4"]["inputs"]["text"] = native["11"]["inputs"]["source"] = generated.negative
    native["12"]["inputs"]["source"] = "Native static text baseline using exactly the APS-generated prompts."
    native["8"]["inputs"]["filename_prefix"] = "native"
    preserved = ["1", "2", "5", "6", "7"]
    require(all(aps[key] == native[key] for key in preserved), "baseline changed protected model/sampling nodes")
    return {"aps_api": aps, "native_api": native,
            "aps_canvas": canvas_workflow(aps, info, "APS independent native-default validation"),
            "native_canvas": canvas_workflow(native, info, "Native static text parity baseline; not the missing fused workflow"),
            "generation": generated.to_dict(), "parameters": {"checkpoint": checkpoint, "lora": lora, **strengths, **sampler, **latent},
            "preserved_node_ids": preserved, "comparison_scope": "same-prompt native pipeline parity, not original fused workflow or quality improvement"}
