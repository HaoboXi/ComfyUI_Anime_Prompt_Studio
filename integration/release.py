"""Deterministic local ZIP packaging and verified extraction; no publishing."""

import ast
import hashlib
from pathlib import Path, PurePosixPath
import os
import stat
import tempfile
import tomllib
import zipfile

from ..core.schema import require
from ..core.storage import atomic_write_json, canonical_bytes, parse_json

PACKAGE_ROOT = "ComfyUI_Anime_Prompt_Studio"
MANIFEST_NAME = "PACKAGE_MANIFEST.json"
ROOT_FILES = {"__init__.py", "api.py", "config.py", "nodes.py", "pyproject.toml", "README.md", "CHANGELOG.md"}
DIRECTORIES = {"core", "adapters", "data", "js", "docs", "examples", "tests", "tools", "integration", "workflows"}
EXCLUDED_PARTS = {".runtime", ".git", ".venv", "__pycache__", "node_modules", "user_data", "dist"}
WEIGHT_SUFFIXES = {".safetensors", ".ckpt", ".pt", ".pth", ".gguf", ".onnx"}
MAX_UNPACKED = 100 * 1024 * 1024


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def project_metadata(root):
    root = Path(root)
    config = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    version = None
    for node in ast.parse((root / "__init__.py").read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id == "__version__" for target in node.targets):
            version = ast.literal_eval(node.value)
    require(version == config["project"]["version"], "package version does not match pyproject")
    require(config["tool"]["aps"]["release-channel"] == "candidate", "unreviewed release channel")
    return config


def payload_files(root):
    root = Path(root).resolve()
    paths = []
    for name in sorted(ROOT_FILES | DIRECTORIES):
        base = root / name
        require(base.exists(), f"missing release input: {name}")
        require(not base.is_symlink(), f"release source symlink not allowed: {name}")
        candidates = base.rglob("*") if base.is_dir() else [base]
        for path in candidates:
            relative = path.relative_to(root)
            if any(part in EXCLUDED_PARTS for part in relative.parts) or path.suffix in (".pyc", ".pyo"):
                continue
            # The current ZIP hash lives in an external verification file. Never
            # introduce a self-referential package/evidence hash cycle.
            if relative.as_posix().startswith("docs/evidence/STAGE6_"):
                continue
            require(not path.is_symlink(), f"release symlink not allowed: {relative}")
            if path.is_file():
                require(path.resolve().is_relative_to(root), "release file outside source")
                require(path.suffix.lower() not in WEIGHT_SUFFIXES, "model weights must not be packaged")
                paths.append(path)
    return sorted(paths, key=lambda path: path.relative_to(root).as_posix())


def build_release(root, output_directory):
    root = Path(root).resolve()
    metadata = project_metadata(root)
    version = metadata["project"]["version"]
    content = {path.relative_to(root).as_posix(): path.read_bytes() for path in payload_files(root)}
    manifest = {"schema_version": 1, "package_root": PACKAGE_ROOT, "version": version, "channel": "candidate",
                "engine_version": metadata["tool"]["aps"]["engine-version"], "requires_python": metadata["project"]["requires-python"],
                "license_status": metadata["tool"]["aps"]["license-status"],
                "pending_acceptance": ["real browser UI", "original fused workflow comparison", "cross-machine installation"],
                "excludes": sorted(EXCLUDED_PARTS),
                "files": {name: {"bytes": len(data), "sha256": sha256(data)} for name, data in content.items()}}
    content[MANIFEST_NAME] = canonical_bytes(manifest) + b"\n"
    output_directory = Path(output_directory)
    output_directory.mkdir(parents=True, exist_ok=True)
    final = output_directory / f"{PACKAGE_ROOT}-{version}.zip"
    descriptor, temporary = tempfile.mkstemp(prefix=".aps-release-", suffix=".zip", dir=output_directory)
    os.close(descriptor)
    try:
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
            for name, data in sorted(content.items()):
                info = zipfile.ZipInfo(f"{PACKAGE_ROOT}/{name}", date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o100644 << 16
                info.create_system = 3
                archive.writestr(info, data)
        verify_release(temporary)
        os.replace(temporary, final)
    finally:
        Path(temporary).unlink(missing_ok=True)
    digest = sha256(final.read_bytes())
    checksum = output_directory / f"{final.name}.sha256"
    descriptor, temporary = tempfile.mkstemp(prefix=".aps-checksum-", dir=output_directory)
    try:
        with os.fdopen(descriptor, "w", encoding="ascii", newline="\n") as stream:
            stream.write(f"{digest}  {final.name}\n")
            stream.flush(); os.fsync(stream.fileno())
        os.replace(temporary, checksum)
    finally:
        Path(temporary).unlink(missing_ok=True)
    validation = final.with_name(final.name + ".validation.json")
    previous = parse_json(validation.read_text(encoding="utf-8")) if validation.exists() else {}
    if previous.get("zip_sha256") != digest:
        atomic_write_json(validation, {"schema_version": 1, "version": version, "zip_sha256": digest,
                                     "success": False, "status": "not_yet_verified_for_this_archive"}, backup=False)
    return {"zip": str(final.resolve()), "sha256": digest, "checksum": str(checksum.resolve()),
            "version": version, "payload_file_count": len(manifest["files"]), "zip_bytes": final.stat().st_size}


def verify_release(path):
    with zipfile.ZipFile(path) as archive:
        members = archive.infolist()
        names = [item.filename for item in members]
        require(len(names) == len(set(names)) and len(names) <= 2000, "duplicate or excessive ZIP entries")
        require(sum(item.file_size for item in members) <= MAX_UNPACKED, "ZIP uncompressed size exceeds limit")
        for item in members:
            name = PurePosixPath(item.filename)
            require("\\" not in item.filename and ":" not in item.filename and not name.is_absolute()
                    and ".." not in name.parts and len(name.parts) >= 2 and name.parts[0] == PACKAGE_ROOT,
                    "unsafe ZIP member path")
            require(not stat.S_ISLNK(item.external_attr >> 16) and not item.is_dir(), "ZIP contains a symlink or unexpected directory entry")
            require(not any(part in EXCLUDED_PARTS for part in name.parts), "ZIP contains excluded runtime/user content")
        manifest_path = f"{PACKAGE_ROOT}/{MANIFEST_NAME}"
        require(manifest_path in names, "package manifest missing")
        manifest = parse_json(archive.read(manifest_path).decode("utf-8"), "package manifest")
        require(manifest.get("schema_version") == 1 and manifest.get("package_root") == PACKAGE_ROOT, "invalid manifest")
        expected = {f"{PACKAGE_ROOT}/{name}" for name in manifest["files"]} | {manifest_path}
        require(set(names) == expected, "ZIP payload differs from manifest")
        for name, value in manifest["files"].items():
            data = archive.read(f"{PACKAGE_ROOT}/{name}")
            require(len(data) == value["bytes"] and sha256(data) == value["sha256"], f"package integrity error: {name}")
        for required in ("__init__.py", "nodes.py", "api.py", "data/profiles/illustrious_xl.json", "data/rules/illustrious_xl.json", "js/extension.js", "js/styles.css"):
            require(required in manifest["files"], f"required runtime file missing: {required}")
        return manifest


def extract_release(path, destination):
    manifest = verify_release(path)
    destination = Path(destination).resolve()
    target = destination / PACKAGE_ROOT
    require(not target.exists(), "install destination already exists; no existing plugin was overwritten")
    destination.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path) as archive:
        for item in archive.infolist():
            output = (destination / item.filename).resolve()
            require(output.is_relative_to(destination), "ZIP target outside destination")
            output.parent.mkdir(parents=True, exist_ok=True)
            with output.open("xb") as stream:
                stream.write(archive.read(item))
    return target, manifest
