"""Read-only catalog assembled from independent builtin and user JSON entries."""

from copy import deepcopy
import hashlib
from pathlib import Path

from ..config import COLLECTIONS, DATA_ROOT
from .schema import ValidationError, require, validate_entry, validate_profile
from .storage import canonical_bytes, read_json


class Catalog:
    def __init__(self, entries, profile):
        self._entries = {key: {} for key in COLLECTIONS}
        ids = set()
        for category, items in entries.items():
            require(category in COLLECTIONS, "unknown category", category)
            for entry in items:
                validate_entry(entry, category)
                require(entry["id"] not in ids, "duplicate global entry ID", entry["id"], "INVALID_DATA")
                ids.add(entry["id"])
                self._entries[category][entry["id"]] = deepcopy(entry)
        self._profile = deepcopy(validate_profile(profile))
        for entry in self._entries["character"].values():
            for key, category in (("default_outfit", "outfit"), ("default_expression", "expression")):
                if entry.get(key) is not None:
                    require(entry[key] in self._entries[category], "missing reference", f"{entry['id']}.{key}", "INVALID_DATA")
        self.digest = hashlib.sha256(canonical_bytes(self._entries)).hexdigest()
        self.profile_digest = hashlib.sha256(canonical_bytes(self._profile)).hexdigest()

    @classmethod
    def load(cls, builtin_root=DATA_ROOT, user_root=None):
        entries = {key: {} for key in COLLECTIONS}
        sources = [(Path(builtin_root), False)]
        if user_root is not None:
            sources.append((Path(user_root), True))
        for root, user in sources:
            for category, directory in COLLECTIONS.items():
                seen = set()
                for path in sorted((root / directory).glob("*.json")):
                    require(path.resolve().is_relative_to(root.resolve()), "catalog file outside root", str(path))
                    entry = read_json(path)
                    try:
                        validate_entry(entry, category)
                        entry_id = entry["id"]
                        require(entry_id not in seen, "duplicate entry ID", entry_id, "INVALID_DATA")
                        seen.add(entry_id)
                        exists = entry_id in entries[category]
                        require(not exists or (user and entry.get("overrides") == entry_id),
                                "collision requires explicit overrides", entry_id, "INVALID_DATA")
                        require(not entry.get("overrides") or (user and exists), "override target missing", entry_id, "INVALID_DATA")
                    except ValidationError as exc:
                        raise ValidationError(str(exc), str(path), "INVALID_DATA") from exc
                    entries[category][entry_id] = entry
        return cls({key: list(value.values()) for key, value in entries.items()},
                   read_json(Path(builtin_root) / "profiles" / "illustrious_xl.json"))

    @property
    def profile(self):
        return deepcopy(self._profile)

    def entries(self, category):
        require(category in COLLECTIONS, "unknown category", category)
        return deepcopy(sorted(self._entries[category].values(), key=lambda item: item["id"]))

    def get(self, category, entry_id):
        require(category in COLLECTIONS and entry_id in self._entries[category],
                "unknown catalog ID", f"{category}.{entry_id}", "MISSING_REFERENCE")
        return deepcopy(self._entries[category][entry_id])
