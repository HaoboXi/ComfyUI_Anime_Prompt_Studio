"""Thin ComfyUI node wrappers; importable without ComfyUI or third-party packages."""

from .config import MAX_SEED
from .core.catalog import Catalog
from .core.engine import generate_prompt
from .core.schema import ValidationError, config_with_overrides, require
from .core.serializer import merge_prompt
from .core.storage import canonical_bytes, parse_json
from .core.validator import validate_prompt_text
from .core.rules import RuleSet
from .config import ENGINE_VERSION

MAX_CONFIG_BYTES = 256 * 1024


def parse_composer_config(model_profile, seed, config_json):
    require(isinstance(config_json, str), "expected JSON string", "config_json")
    require(len(config_json.encode("utf-8")) <= MAX_CONFIG_BYTES, "config exceeds 256 KiB", "config_json")
    return config_with_overrides(parse_json(config_json, "config_json"), model_profile, seed)


def json_string(value):
    return canonical_bytes(value).decode("utf-8")


class APSPromptComposer:
    CATEGORY = "Anime Prompt Studio"
    RETURN_TYPES = ("STRING", "STRING", "STRING", "STRING")
    RETURN_NAMES = ("positive", "negative", "report", "metadata")
    FUNCTION = "compose"
    DESCRIPTION = "Generate Illustrious XL prompts without opening a panel or loading models."

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "model_profile": (["illustrious_xl"],),
            "seed": ("INT", {"default": 42, "min": -1, "max": MAX_SEED, "control_after_generate": False}),
            "config_json": ("STRING", {"default": '{"schema_version":1}', "multiline": True, "dynamicPrompts": False}),
        }}

    @classmethod
    def VALIDATE_INPUTS(cls, model_profile, seed, config_json):
        try:
            parse_composer_config(model_profile, seed, config_json)
        except ValidationError as exc:
            return str(exc)
        return True

    @classmethod
    def IS_CHANGED(cls, model_profile, seed, config_json):
        if seed == -1:
            return float("nan")
        catalog = Catalog.load()
        return (ENGINE_VERSION, catalog.digest, catalog.profile_digest, RuleSet.load().digest)

    def compose(self, model_profile, seed, config_json):
        config = parse_composer_config(model_profile, seed, config_json)
        result = generate_prompt(config)
        return result.positive, result.negative, json_string(result.report), json_string(result.metadata)


class APSPromptValidator:
    CATEGORY = "Anime Prompt Studio"
    RETURN_TYPES = ("STRING", "STRING")
    RETURN_NAMES = ("text", "report")
    FUNCTION = "validate"
    DESCRIPTION = "Check syntax, exact duplicates and potential conflicts. Raw text semantic matches are advisory."

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "text": ("STRING", {"default": "", "multiline": True, "dynamicPrompts": False}),
            "model_profile": (["illustrious_xl"],),
            "auto_fix": ("BOOLEAN", {"default": False}),
        }}

    def validate(self, text, model_profile, auto_fix):
        result = validate_prompt_text(text, model_profile, auto_fix)
        return result.text, json_string(result.report)


class APSPromptMerge:
    CATEGORY = "Anime Prompt Studio"
    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("text",)
    FUNCTION = "merge"
    DESCRIPTION = "Append or merge exact tags; supplement_first orders supplement tags first."

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "main": ("STRING", {"default": "", "multiline": True, "dynamicPrompts": False}),
            "supplement": ("STRING", {"default": "", "multiline": True, "dynamicPrompts": False}),
            "mode": (["append", "deduplicate", "supplement_first"],),
        }}

    def merge(self, main, supplement, mode):
        return (merge_prompt(main, supplement, mode),)


NODE_CLASS_MAPPINGS = {
    "APSPromptComposer": APSPromptComposer,
    "APSPromptValidator": APSPromptValidator,
    "APSPromptMerge": APSPromptMerge,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    node_id: f"Anime Prompt Studio - {label}"
    for node_id, label in (("APSPromptComposer", "Prompt Composer"),
                           ("APSPromptValidator", "Prompt Validator"),
                           ("APSPromptMerge", "Prompt Merge"))
}
