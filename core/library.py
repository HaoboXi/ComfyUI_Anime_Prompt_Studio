"""User-scoped presets and favorites; no HTTP or host imports."""

from .catalog import Catalog
from .engine import generate_prompt
from .schema import identifier, require, text
from ..config import COLLECTIONS
from .storage import JsonStore, _LOCK


class UserLibrary:
    def __init__(self, root):
        self.store = JsonStore(root)

    def presets(self):
        directory = self.store.root / "presets"
        return [self.store.read("presets", identifier(path.stem)) for path in sorted(directory.glob("*.json"))]

    def save_preset(self, entry_id, name, config, expected_revision):
        identifier(entry_id)
        text(name, "name", False)
        require(len(name) <= 128, "name exceeds 128 characters", "name")
        result = generate_prompt(config)
        return self.store.save("presets", entry_id, {
            "schema_version": 1, "name": name, "config": result.metadata["config"],
            "catalog_digest": result.metadata["catalog_digest"],
        }, expected_revision)

    def delete_preset(self, entry_id, expected_revision):
        require(self.store.path("presets", entry_id).exists(), "unknown preset", "id", "MISSING_REFERENCE")
        return self.store.delete("presets", entry_id, expected_revision)

    def favorites(self):
        path = self.store.path("settings", "favorites")
        return self.store.read("settings", "favorites") if path.exists() else {
            "schema_version": 1, "id": "favorites", "revision": 0, "items": []}

    def toggle_favorite(self, category, entry_id, expected_revision):
        require(isinstance(category, str) and category in COLLECTIONS, "unknown category", "category")
        Catalog.load().get(category, identifier(entry_id))
        with _LOCK:
            current = self.favorites()
            require(current["revision"] == expected_revision, "revision conflict", "expected_revision", "REVISION_CONFLICT")
            target = {"category": category, "id": entry_id}
            items = current["items"]
            items = [item for item in items if item != target] if target in items else [*items, target]
            return self.store.save("settings", "favorites", {
                "schema_version": 1, "items": sorted(items, key=lambda item: (item["category"], item["id"]))}, expected_revision)
