"""Shared constants; no imports from the host application."""

from pathlib import Path

DATA_ROOT = Path(__file__).resolve().parent / "data"
ENGINE_VERSION = "0.1.0"
SCHEMA_VERSION = 1
MAX_SEED = 2**53 - 1
MAX_TEXT = 32768
COLLECTIONS = {
    "character": "characters", "outfit": "outfits", "pose": "poses",
    "expression": "expressions", "gaze": "gazes", "scene": "scenes",
    "composition": "compositions", "lighting": "lighting", "style": "styles",
}
APPEARANCE = ("hair_color", "eye_color", "hair_style")
FIELDS = tuple(COLLECTIONS) + tuple(f"appearance.{key}" for key in APPEARANCE)
COMPONENTS = ("top", "bottom", "legwear", "shoes", "accessories")
POSE_PARTS = ("body", "head", "left_arm", "right_arm", "left_hand", "right_hand", "legs", "camera")
