"""Install the candidate ZIP into a clean tracked ComfyUI snapshot and verify it.

No source ComfyUI files, plugins, user data or models are modified. Existing Python
dependencies are reused, so this is not a claim of testing a second machine.
"""

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import socket
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
import zipfile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("aps", ROOT / "__init__.py", submodule_search_locations=[str(ROOT)])
aps = importlib.util.module_from_spec(spec)
sys.modules["aps"] = aps
spec.loader.exec_module(aps)

from aps.core.schema import require
from aps.core.storage import atomic_write_json, read_json
from aps.integration.release import extract_release, sha256, verify_release


def request(base, route, body=None):
    req = urllib.request.Request(base + route, data=None if body is None else json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as response:
        return json.load(response)


def api(base, route, body=None):
    result = request(base, "/aps/v1" + route, body)
    require(result["ok"], f"API failed: {result}")
    return result["data"]


def core_snapshot(source, destination, archive_path):
    commit = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
    subprocess.run(["git", "-C", str(source), "archive", "--format=zip", f"--output={archive_path}", "HEAD"], check=True)
    skipped = {"custom_nodes", "models", "user", "input", "output", "temp"}
    destination.mkdir(parents=True, exist_ok=False)
    with zipfile.ZipFile(archive_path) as archive:
        for item in archive.infolist():
            parts = Path(item.filename).parts
            require(not Path(item.filename).is_absolute() and ".." not in parts and "\\" not in item.filename, "unsafe core archive path")
            if not parts or parts[0] in skipped:
                continue
            require(not stat.S_ISLNK(item.external_attr >> 16), "core snapshot contains a symlink")
            target = (destination / item.filename).resolve()
            require(target.is_relative_to(destination.resolve()), "core snapshot path outside workspace")
            if item.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(archive.read(item))
    for name in skipped:
        (destination / name).mkdir(exist_ok=True)
    for name in ("checkpoints", "loras", "vae", "text_encoders", "diffusion_models"):
        (destination / "models" / name).mkdir(exist_ok=True)
    return commit


LAUNCHER = '''import json, os, runpy, sys, tempfile
from pathlib import Path
clean, original, development, audit = (Path(value).resolve() for value in sys.argv[1:5])
arguments = sys.argv[5:]
blocked = {original, development}
removed = [value for value in sys.path if Path(value or '.').resolve() in blocked]
sys.path = [str(clean)] + [value for value in sys.path if Path(value or '.').resolve() not in blocked and Path(value or '.').resolve() != clean]
assert not any(name in sys.modules for name in ('folder_paths', 'server', 'nodes', 'comfy')), 'Comfy modules preloaded before isolation'
assert all(Path(value or '.').resolve() not in blocked for value in sys.path)
data = {'clean_core':str(clean),'removed_paths':removed,'sys_path':sys.path,'original_core_on_sys_path':False,'development_root_on_sys_path':False}
with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=audit.parent,delete=False) as stream:
    json.dump(data,stream,ensure_ascii=False);stream.flush();os.fsync(stream.fileno());temporary=stream.name
os.replace(temporary,audit)
sys.argv = [str(clean/'main.py'), *arguments]
runpy.run_path(str(clean/'main.py'),run_name='__main__')
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zip", type=Path, required=True)
    parser.add_argument("--comfy-root", type=Path, required=True)
    args = parser.parse_args()
    archive, original = args.zip.resolve(), args.comfy_root.resolve()
    manifest = verify_release(archive)
    run = ROOT / ".runtime" / f"clean_install_{uuid.uuid4().hex[:10]}"
    run.mkdir(parents=True, exist_ok=False)
    clean = run / "ComfyUI"
    print("Exporting a clean tracked ComfyUI snapshot; excluding all models/plugins/user data.", flush=True)
    commit = core_snapshot(original, clean, run / "core_snapshot.zip")
    plugin, _ = extract_release(archive, clean / "custom_nodes")
    require([path.name for path in (clean / "custom_nodes").iterdir()] == [plugin.name], "clean custom_nodes isn't isolated")
    outside = run / "unrelated_working_directory"
    outside.mkdir()
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"}
    env.pop("PYTHONPATH", None)
    probe = subprocess.run([sys.executable, "-I", "-S", str(plugin / "tools" / "generate.py"),
                            "--config", str(plugin / "examples" / "core_config.json"), "--seed", "42"],
                           cwd=outside, capture_output=True, text=True, encoding="utf-8", env=env, check=True)
    generated = json.loads(probe.stdout)
    require(generated["actual_seed"] == 42 and "blue hair" in generated["positive"], "unpacked standalone CLI failed")
    print("Unpacked standalone CLI passed from an unrelated cwd with -I -S.", flush=True)
    tests = subprocess.run([sys.executable, "-s", "-m", "unittest", "discover", "-q"], cwd=plugin,
                           capture_output=True, text=True, encoding="utf-8", env=env)
    (run / "unit_tests.log").write_text(tests.stdout + tests.stderr, encoding="utf-8")
    require(tests.returncode == 0, "unpacked unit tests failed; inspect unit_tests.log")
    count = re.search(r"Ran (\d+) tests", tests.stdout + tests.stderr)
    require(count is not None, "could not confirm unpacked test count")
    print(f"Unpacked unit tests passed: {count.group(1)} tests.", flush=True)
    launcher = run / "launch_clean.py"
    launcher.write_text(LAUNCHER, encoding="utf-8")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0)); port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    args_main = ["--cpu", "--listen", "127.0.0.1", "--port", str(port), "--disable-auto-launch", "--disable-api-nodes",
                 "--user-directory", str(clean / "user"), "--output-directory", str(clean / "output"),
                 "--input-directory", str(clean / "input"), "--temp-directory", str(clean / "temp"), "--database-url", "sqlite:///:memory:"]
    command = [sys.executable, "-I", str(launcher), str(clean), str(original), str(ROOT), str(run / "path_audit.json"), *args_main]
    process = None
    evidence = {"schema_version": 1, "version": manifest["version"], "zip": str(archive), "zip_sha256": sha256(archive.read_bytes()),
                "comfy_commit": commit, "clean_core": str(clean), "installed_plugin": str(plugin),
                "existing_python_dependencies_reused": True, "new_machine_tested": False,
                "unpacked_core_cli_isolated": True, "unpacked_python_tests": int(count.group(1)), "success": False}

    def start(log_name):
        stream = (run / log_name).open("w", encoding="utf-8")
        child = subprocess.Popen(command, cwd=clean, stdout=stream, stderr=subprocess.STDOUT, env=env,
                                 creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        stream.close()
        deadline = time.monotonic() + 120
        try:
            while True:
                require(child.poll() is None, f"clean server exited; inspect {log_name}")
                try:
                    if request(base, "/aps/v1/health")["ok"]:
                        return child
                except (urllib.error.URLError, TimeoutError):
                    pass
                require(time.monotonic() < deadline, f"clean server startup timed out: {log_name}")
                time.sleep(0.25)
        except BaseException:
            stop(child)
            raise

    def stop(child):
        if child is not None and child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=15)
            except subprocess.TimeoutExpired:
                child.kill(); child.wait(timeout=10)

    try:
        process = start("server_first.log")
        print(f"Clean CPU server ready at {base}; verifying only the ZIP plugin is installed.", flush=True)
        health = api(base, "/health")
        require(health["plugin_version"] == manifest["version"] and health["storage_mode"] == "comfy_user", "health/version/user storage mismatch")
        info = request(base, "/object_info")
        custom = {name for name, value in info.items() if value.get("python_module", "").startswith("custom_nodes.")}
        require(custom == {"APSPromptComposer", "APSPromptValidator", "APSPromptMerge"}, f"unexpected custom nodes: {custom}")
        require(info["CheckpointLoaderSimple"]["input"]["required"]["ckpt_name"][0] == [], "clean core sees source checkpoints")
        require(info["LoraLoader"]["input"]["required"]["lora_name"][0] == [], "clean core sees source LoRAs")
        require(api(base, "/presets") == [] and api(base, "/favorites")["items"] == [], "clean user data isn't empty")
        extensions = request(base, "/extensions")
        extension = next((value for value in extensions if value.endswith(f"/{plugin.name}/extension.js")), None)
        require(extension is not None, "ZIP frontend extension not discovered")
        for name in ("extension.js", "panel.js", "state.js", "components.js", "report.js", "styles.css"):
            url = base + extension.removesuffix("extension.js") + name
            with urllib.request.urlopen(url, timeout=10) as response:
                actual = response.read()
            require(hashlib.sha256(actual).hexdigest() == manifest["files"][f"js/{name}"]["sha256"], f"served frontend differs from ZIP: {name}")
        graph = read_json(plugin / "examples" / "APS_Model_Free_API.json")
        config = json.loads(graph["1"]["inputs"]["config_json"])
        expected = api(base, "/generate", {"config": config, "seed": 42})
        submitted = request(base, "/prompt", {"prompt": graph})
        prompt_id = submitted["prompt_id"]
        deadline = time.monotonic() + 30
        while True:
            history = request(base, f"/history/{prompt_id}")
            if prompt_id in history:
                history = history[prompt_id]; break
            require(time.monotonic() < deadline, "clean queue timed out")
            time.sleep(0.2)
        require(history["status"]["status_str"] == "success", "clean queue execution failed")
        require(history["outputs"]["10"]["text"][0] == expected["positive"] + ", integration_note", "clean queued positive mismatch")
        require(history["outputs"]["11"]["text"][0] == expected["negative"], "clean queued negative mismatch")
        require(json.loads(history["outputs"]["13"]["text"][0]) == expected["metadata"], "clean queued metadata mismatch")
        preset = api(base, "/presets/save", {"id": "clean_install", "name": "隔离安装验证", "config": expected["metadata"]["config"], "expected_revision": 0})
        favorites = api(base, "/favorites/toggle", {"category": "expression", "id": "calm", "expected_revision": 0})
        require((clean / "user" / "default" / "aps" / "presets" / "clean_install.json").is_file(), "user preset wasn't stored in clean ComfyUI user directory")
        stop(process); process = None
        process = start("server_restart.log")
        require(api(base, "/presets")[0] == preset, "preset did not persist across clean restart")
        require(api(base, "/favorites") == favorites, "favorites did not persist across clean restart")
        evidence.update(success=True, registered_custom_nodes=sorted(custom), checkpoints_visible=0, loras_visible=0,
                        frontend_resources_match_manifest=True, queue_prompt_id=prompt_id, queue_matches_core=True,
                        user_data_persists_after_restart=True, no_wardrobe_dependency=True, path_audit=read_json(run / "path_audit.json"),
                        real_browser_ui_tested=False, original_fused_comparison=False)
        print("PASS: clean ZIP-only install, empty models, queue parity, frontend bytes and restart persistence.", flush=True)
    except Exception as exc:
        evidence["error"] = str(exc)
        raise
    finally:
        stop(process)
        evidence["test_server_stopped"] = process is None or process.poll() is not None
        evidence["logs_directory"] = str(run)
        atomic_write_json(run / "result.json", evidence, backup=False)
        sidecar = archive.with_name(archive.name + ".validation.json")
        atomic_write_json(sidecar, evidence, backup=False)
        print(f"Install evidence: {sidecar}", flush=True)


if __name__ == "__main__":
    main()
