"""Convert independent catalog entries to scoped records without string flattening."""

from copy import deepcopy

from ..config import COMPONENTS, POSE_PARTS


def record(tag, field, section, source):
    return {"text": tag, "field_id": field, "section": section, "source": source,
            "locked": False, "subject_id": "subject_1", "moment_id": "moment_1"}


def empty(source="off"):
    return {"ids": [], "tags": [], "source": source}


def from_tags(tags, field, source="manual"):
    section = "appearance" if field.startswith("appearance.") else {"character": "identity", "pose": "body"}.get(field, field)
    return {"ids": [], "tags": [record(tag, field, section, source) for tag in tags], "source": source}


def from_entries(entries, field, source):
    result = {"ids": [entry["id"] for entry in entries], "tags": [], "source": source}
    for entry in entries:
        for tag in entry.get("tags", []):
            section = ("count" if tag in ("1girl", "1boy", "solo", "2girls", "2boys", "multiple girls", "multiple boys") else "identity") if field == "character" else "body" if field == "pose" else field
            result["tags"].append(record(tag, field, section, source))
        if field == "outfit":
            for part in COMPONENTS:
                result["tags"].extend(record(tag, field, "outfit", source) for tag in entry["components"].get(part, []))
        if field == "pose":
            for part in POSE_PARTS:
                section = "hands" if "hand" in part else "composition" if part == "camera" else "body"
                result["tags"].extend(record(tag, field, section, source) for tag in entry.get(part, []))
    return result


def lock_snapshot(snapshot):
    result = deepcopy(snapshot)
    for tag in result["tags"]:
        tag["locked"] = True
    return result
