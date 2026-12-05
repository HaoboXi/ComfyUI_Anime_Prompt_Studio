"""Versioned JSON storage with same-directory atomic replacement and backups."""

import json
import os
from pathlib import Path
import tempfile
import threading
import uuid
from copy import deepcopy

from .schema import ValidationError, identifier, integer, require, version

_LOCK = threading.RLock()


def canonical_bytes(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"duplicate JSON key: {key}", code="INVALID_DATA")
        result[key] = value
    return result


def parse_json(value, field="json"):
    require(isinstance(value, str), "expected JSON string", field, "INVALID_DATA")
    try:
        return json.loads(value, object_pairs_hook=_pairs,
                          parse_constant=lambda value: (_ for _ in ()).throw(ValueError(f"invalid number: {value}")))
    except (ValueError, RecursionError) as exc:
        raise ValidationError(str(exc), field, "INVALID_DATA") from exc


def read_json(path):
    path = Path(path)
    try:
        value = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as exc:
        raise ValidationError(str(exc), str(path), "INVALID_DATA") from exc
    return parse_json(value, str(path))


def _replace_bytes(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def atomic_write_json(path, value, *, backup=True):
    """Caller owns schema validation; serialization happens before touching old data."""
    payload = canonical_bytes(value) + b"\n"
    path = Path(path)
    with _LOCK:
        if path.exists() and backup:
            read_json(path)  # Never overwrite corrupted user data.
            backup_path = path.parent / "backups" / f"{path.stem}.{uuid.uuid4().hex}.json"
            _replace_bytes(backup_path, path.read_bytes())
        _replace_bytes(path, payload)


def migrate_json(path, migrations, target=1):
    """Run trusted, explicitly supplied migration functions; never data-provided code."""
    with _LOCK:
        current = read_json(path)
        require(isinstance(current, dict), "expected versioned object", str(path))
        old_version = current.get("schema_version")
        integer(old_version, "schema_version")
        require(old_version <= target, "future schema version", "schema_version", "UNSUPPORTED_VERSION")
        original = deepcopy(current)
        while old_version < target:
            require(old_version in migrations, "missing migration step", "schema_version")
            current = migrations[old_version](deepcopy(current))
            require(isinstance(current, dict) and type(current.get("schema_version")) is int
                    and current["schema_version"] == old_version + 1, "migration must advance one version", "schema_version")
            old_version += 1
        if current != original:
            atomic_write_json(path, current)
        return current


class JsonStore:
    """Explicit-root, revision-controlled storage for future user-facing services."""

    def __init__(self, root):
        self.root = Path(root).resolve()

    def path(self, namespace, entry_id):
        identifier(namespace, "namespace")
        identifier(entry_id)
        path = (self.root / namespace / f"{entry_id}.json").resolve()
        require(path.is_relative_to(self.root), "path outside user storage", "id")
        return path

    def read(self, namespace, entry_id):
        value = read_json(self.path(namespace, entry_id))
        require(isinstance(value, dict), "expected versioned object")
        version(value.get("schema_version"))
        integer(value.get("revision"), "revision", 1)
        require(value.get("id") == entry_id, "stored ID differs from filename", "id")
        return value

    def save(self, namespace, entry_id, value, expected_revision=0):
        require(isinstance(value, dict), "expected object")
        version(value.get("schema_version"))
        integer(expected_revision, "expected_revision")
        path = self.path(namespace, entry_id)
        with _LOCK:
            revision = self.read(namespace, entry_id)["revision"] if path.exists() else 0
            require(revision == expected_revision, "revision conflict", "expected_revision", "REVISION_CONFLICT")
            result = deepcopy(value)
            result.update(id=entry_id, revision=revision + 1)
            atomic_write_json(path, result)
            return result

    def delete(self, namespace, entry_id, expected_revision):
        path = self.path(namespace, entry_id)
        integer(expected_revision, "expected_revision", 1)
        with _LOCK:
            current = self.read(namespace, entry_id)
            require(current["revision"] == expected_revision, "revision conflict", "expected_revision", "REVISION_CONFLICT")
            # Deletion is recoverable and never rewrites a user file in place.
            backup = path.parent / "backups" / f"{path.stem}.{uuid.uuid4().hex}.json"
            _replace_bytes(backup, path.read_bytes())
            path.unlink()
            return entry_id
