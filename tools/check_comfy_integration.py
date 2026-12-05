"""Run a temporary CPU ComfyUI with APS, exercise queues, then stop only that process.

Usage (ComfyUI's Python): python tools/check_comfy_integration.py --comfy-root PATH
No model is loaded, no installed plugin is overwritten, and the main server is untouched.
"""

import argparse
import importlib.util
import http.client
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("aps", ROOT / "__init__.py", submodule_search_locations=[str(ROOT)])
aps = importlib.util.module_from_spec(spec)
sys.modules["aps"] = aps
spec.loader.exec_module(aps)

from aps.core.storage import atomic_write_json, read_json
from aps.nodes import APSPromptComposer, APSPromptMerge
from aps.core.resolver import record


def request(base, route, body=None):
    payload = None if body is None else json.dumps(body, allow_nan=False).encode("utf-8")
    req = urllib.request.Request(base + route, data=payload, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as exc:
        return exc.code, json.load(exc)


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def preview(prompt, node_id, source):
    prompt[str(node_id)] = {"class_type": "PreviewAny", "inputs": {"source": source}}


def queue_and_wait(base, prompt):
    status, submitted = request(base, "/prompt", {"prompt": prompt})
    check(status == 200, f"Prompt rejected: {submitted}")
    prompt_id = submitted["prompt_id"]
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        _, history = request(base, f"/history/{prompt_id}")
        if prompt_id in history:
            record = history[prompt_id]
            check(record["status"]["status_str"] == "success", f"Execution failed: {record['status']}")
            return record
        time.sleep(0.15)
    raise TimeoutError(f"Queue did not finish: {prompt_id}")


def cached_nodes(history):
    return {node for event, payload in history["status"]["messages"]
            if event == "execution_cached" for node in payload["nodes"]}


def ui_text(history, node_id):
    return history["outputs"][str(node_id)]["text"][0]


def run_checks(base):
    _, info = request(base, "/object_info")
    for node_id, cls in aps.NODE_CLASS_MAPPINGS.items():
        check(node_id in info, f"Unregistered: {node_id}")
        check(info[node_id]["output"] == list(cls.RETURN_TYPES), f"Wrong output types: {node_id}")
    check(info["CLIPTextEncode"]["input"]["required"]["text"][0] == "STRING", "Native CLIP text input changed")
    for node_id in ("APSPromptValidator", "APSPromptMerge"):
        check(node_id in info, f"Unregistered: {node_id}")
    prompt = read_json(ROOT / "examples" / "APS_Model_Free_API.json")
    config_json = prompt["1"]["inputs"]["config_json"]
    first = queue_and_wait(base, prompt)
    expected = APSPromptComposer().compose("illustrious_xl", 42, config_json)
    expected_positive = APSPromptMerge().merge(expected[0], "masterpiece, integration_note", "deduplicate")[0]
    check(ui_text(first, 10) == expected_positive, "Queued positive differs from standalone core")
    check(ui_text(first, 11) == expected[1], "Queued negative differs from standalone core")
    check(json.loads(ui_text(first, 13)) == json.loads(expected[3]), "Queued metadata differs from standalone core")
    check(any(item["code"] == "VALIDATION_SCOPE" for item in json.loads(ui_text(first, 12))), "Validator scope missing")
    second = queue_and_wait(base, prompt)
    check("1" in cached_nodes(second), "Fixed seed Composer was not cached")
    check(ui_text(second, 10) == ui_text(first, 10), "Fixed seed cache changed prompt")
    prompt["1"]["inputs"]["seed"] = -1
    random_one = queue_and_wait(base, prompt)
    random_two = queue_and_wait(base, prompt)
    check("1" not in cached_nodes(random_one) and "1" not in cached_nodes(random_two), "Random seed Composer was cached")
    seed_one = json.loads(ui_text(random_one, 13))["actual_seed"]
    seed_two = json.loads(ui_text(random_two, 13))["actual_seed"]
    check(seed_one != seed_two, "Random runs reused actual_seed")
    # Native input validation traverses both real CLIPTextEncode nodes. Missing
    # CLIP is intentional: the request must be rejected before any model execution.
    clip_graph = {"1": prompt["1"],
                  "2": {"class_type": "CLIPTextEncode", "inputs": {"text": ["1", 0]}},
                  "3": {"class_type": "CLIPTextEncode", "inputs": {"text": ["1", 1]}}}
    preview(clip_graph, 20, ["2", 0])
    preview(clip_graph, 21, ["3", 0])
    status, rejected = request(base, "/prompt", {"prompt": clip_graph})
    check(status == 400, "Unconnected CLIP graph should fail preflight")
    errors = rejected["node_errors"]
    for node_id in ("2", "3"):
        check(node_id in errors, f"Missing native encoder preflight result: {node_id}")
        node_errors = errors[node_id]["errors"]
        check(len(node_errors) == 1 and node_errors[0]["type"] == "required_input_missing"
              and node_errors[0]["extra_info"]["input_name"] == "clip", f"Unexpected native text link error: {node_errors}")
    bad = {"1": {"class_type": "APSPromptComposer", "inputs": {"model_profile": "illustrious_xl", "seed": 42, "config_json": "[]"}}}
    preview(bad, 10, ["1", 0])
    status, invalid = request(base, "/prompt", {"prompt": bad})
    check(status == 400 and "1" in invalid.get("node_errors", {}), "Invalid config accepted by queue")
    return {
        "registered_nodes": list(aps.NODE_CLASS_MAPPINGS), "fixed_seed_queue_matches_core": True,
        "all_three_nodes_executed_without_panel": True, "fixed_seed_cache_hit": True,
        "random_seed_cache_bypassed": True, "random_actual_seeds": [seed_one, seed_two],
        "native_clip_text_links_accepted": True, "native_clip_encoding_executed": False,
        "native_clip_preflight_expected_error": "required_input_missing: clip",
        "invalid_config_rejected_before_queue": True,
        "successful_prompt_ids": [record["prompt"][1] for record in (first, second, random_one, random_two)],
    }


def run_stage3_checks(base):
    def api(route, body=None, status=200):
        actual, result = request(base, "/aps/v1" + route, body)
        check(actual == status, f"APS API {route}: expected {status}, got {actual}: {result}")
        check(result["ok"] == (status == 200), f"Unexpected response envelope: {result}")
        return result.get("data", result.get("error"))

    health = api("/health")
    check(health["storage_mode"] == "comfy_user", "Not using ComfyUI user storage")
    check(len(api("/profiles")) == 1, "Unexpected supported profiles")
    catalog = api("/catalog?category=character&q=blue&limit=1")
    check(catalog["entries"][0]["id"] == "original_blue_traveler", "Catalog search failed")
    api("/catalog?category=bad", status=400)
    api("/catalog?limit=999", status=400)
    first = api("/generate", {"config": {"seed": 42}})
    state = first["metadata"]["config"]
    state["locked_fields"] = ["character", "outfit", "pose"]
    state["locked_values"] = {field: state["resolved_values"][field] for field in state["locked_fields"]}
    rerolled = api("/generate", {"config": state, "operation": {"type": "reroll", "field": "expression"}})
    node_output = APSPromptComposer().compose("illustrious_xl", rerolled["actual_seed"], json.dumps(rerolled["metadata"]["config"]))
    check(node_output[:2] == (rerolled["positive"], rerolled["negative"]), "Automatic reroll preview differs from node output")
    for field, value in first["metadata"]["resolved_values"].items():
        if field != "expression":
            current = rerolled["metadata"]["resolved_values"][field]
            check(current["ids"] == value["ids"] and [tag["text"] for tag in current["tags"]] == [tag["text"] for tag in value["tags"]], f"Local reroll changed {field}")
    state = rerolled["metadata"]["config"]
    state["manual_overrides"] = {"positive": "manual_panel_text", "negative": ""}
    manual = api("/generate", {"config": state})
    check(manual["positive"] == "manual_panel_text" and manual["negative"] == "", "Manual overrides lost")
    saved = api("/presets/save", {"id": "integration_preset", "name": "Integration preset", "config": manual["metadata"]["config"], "expected_revision": 0})
    api("/presets/save", {"id": "integration_preset", "name": "Stale", "config": state, "expected_revision": 0}, status=409)
    loaded = next(item for item in api("/presets") if item["id"] == saved["id"])
    check(loaded["config"]["manual_overrides"]["positive"] == "manual_panel_text", "Saved override missing")
    check(api("/generate", {"config": loaded["config"]})["positive"] == "manual_panel_text", "Preset replay differs")
    favorites = api("/favorites")
    favorite = api("/favorites/toggle", {"category": "character", "id": "original_blue_traveler", "expected_revision": favorites["revision"]})
    check(len(favorite["items"]) == 1, "Favorite not saved")
    api("/favorites/toggle", {"category": "character", "id": "original_blue_traveler", "expected_revision": favorites["revision"]}, status=409)
    api("/favorites/toggle", {"category": [], "id": "calm", "expected_revision": favorite["revision"]}, status=400)
    api("/presets/save", {"id": "../escape", "name": "Invalid", "config": {}, "expected_revision": 0}, status=400)
    api("/generate", {"config": {"seed": True}}, status=400)
    api("/generate", {"config": [], "path": "secret"}, status=400)
    checked = api("/validate", {"text": "blue hair, blue hair, unknown_tag", "auto_fix": True})
    check(checked["text"] == "blue hair, unknown_tag", "Validator API differs")
    for payload, content_type, expected in ((b'{"config":{},"config":{}}', "application/json", 400),
                                            (b"{}", "text/plain", 415), (b" " * (256 * 1024 + 1), "application/json", 413)):
        req = urllib.request.Request(base + "/aps/v1/generate", data=payload, headers={"Content-Type": content_type})
        try:
            urllib.request.urlopen(req, timeout=10)
            raise RuntimeError("Malformed request unexpectedly accepted")
        except urllib.error.HTTPError as exc:
            check(exc.code == expected and json.load(exc)["ok"] is False, "Malformed body response was not structured")
    host, port = base.removeprefix("http://").split(":")
    connection = http.client.HTTPConnection(host, int(port), timeout=10)
    connection.request("POST", "/aps/v1/generate", body=iter([b" " * 16384] * 17),
                       headers={"Content-Type": "application/json"}, encode_chunked=True)
    response = connection.getresponse()
    check(response.status == 413 and json.loads(response.read())["ok"] is False, "Chunked body limit not enforced")
    connection.close()
    api("/presets/delete", {"id": saved["id"], "expected_revision": saved["revision"]})
    check(not any(item["id"] == saved["id"] for item in api("/presets")), "Deleted preset still visible")
    status, extensions = request(base, "/extensions")
    check(any("ComfyUI_Anime_Prompt_Studio" in item and item.endswith("extension.js") for item in extensions), "Frontend extension not served")
    return {"health": health, "api_preview_matches_node_core": True, "local_reroll_preserves_other_fields": True,
            "preset_revision_backup_and_roundtrip": True, "favorites_persisted": True,
            "structured_errors_and_limits": True, "chunked_body_limit": True,
            "extension_discovered": True, "visual_browser_test": False}


def run_stage4_checks(base):
    def api(route, body, expected=200):
        status, result = request(base, "/aps/v1" + route, body)
        check(status == expected, f"Stage 4 {route}: {status} {result}")
        return result.get("data", result.get("error"))

    config = {"seed": 42, "selections": {"pose": {"mode": "custom", "tags": ["sitting", "running"]}}}
    warned = api("/generate", {"config": config})
    issue = next(item for item in warned["report"] if item["code"] == "POSE_CONFLICT")
    check(not issue["resolved"] and len(issue["options"]) == 2, "Warn mode changed manual content")
    auto = api("/generate", {"config": {**config, "validation_mode": "auto_fix"}})
    check("sitting, running" in auto["positive"], "Auto mode guessed between equal manual choices")
    chosen = api("/generate", {"config": {**config, "validation_mode": "manual", "repair_decisions": {issue["id"]: issue["options"][1]["remove"]}}})
    check("running" not in chosen["positive"] and "sitting" in chosen["positive"], "Explicit manual repair did not apply")
    node = APSPromptComposer().compose("illustrious_xl", chosen["actual_seed"], json.dumps(chosen["metadata"]["config"]))
    check(node[:2] == (chosen["positive"], chosen["negative"]), "Repaired API/node output differs")
    config["selections"]["pose"]["constraints"] = {"sitting": {"priority": 20}, "running": {"priority": 10}}
    fixed = api("/generate", {"config": {**config, "validation_mode": "auto_fix"}})
    check("running" not in fixed["positive"], "Declared priority repair did not apply")
    records = [record("sitting", "pose", "body", "random", "body"), record("running", "pose", "body", "manual", "body")]
    records[0]["locked"] = True
    protected = api("/validate", {"records": records, "mode": "auto_fix"})
    check([item["text"] for item in protected["records"]] == ["sitting"], "Locked value was not prioritized")
    records[1]["locked"] = True
    both = api("/validate", {"records": records, "mode": "auto_fix"})
    check(len(both["records"]) == 2 and not next(item for item in both["report"] if item["code"] == "POSE_CONFLICT")["resolved"], "Two locked values were changed")
    records[1]["subject_id"] = "subject_2"
    separate = api("/validate", {"records": records, "mode": "auto_fix"})
    check(not any(item["code"] == "POSE_CONFLICT" for item in separate["report"]), "Different subjects falsely conflicted")
    raw = "solo, 2girls, sitting, running, a painting of a runner"
    checked = api("/validate", {"text": raw, "auto_fix": True})
    check(checked["text"] == raw and any(item["code"] == "POTENTIAL_CONFLICT" for item in checked["report"]), "Raw text was destructively repaired")
    required = api("/validate", {"records": [], "required_fields": ["pose"]})
    check(required["report"][0]["code"] == "MISSING_REQUIRED_FIELD", "Required field check missing")
    api("/validate", {"records": [], "decisions": []}, expected=400)
    api("/validate", {"records": [], "text": "ambiguous"}, expected=400)
    return {"warn_auto_manual_modes": True, "manual_and_locked_content_protected": True,
            "different_subjects_not_conflicted": True, "repair_report_and_node_parity": True,
            "raw_text_advisory_only": True, "structured_requests_validated": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--comfy-root", type=Path, required=True)
    parser.add_argument("--stage3", action="store_true", help="also check APS routes and DOM interaction tests")
    parser.add_argument("--stage4", action="store_true", help="also check scoped semantic API modes (implies --stage3)")
    args = parser.parse_args()
    comfy = args.comfy_root.resolve()
    check((comfy / "main.py").is_file(), "ComfyUI main.py not found")
    runtime = ROOT / ".runtime" / f"stage2_{uuid.uuid4().hex[:10]}"
    for name in ("user", "input", "output", "temp"):
        (runtime / name).mkdir(parents=True, exist_ok=True)
    # JSON-quoted scalars are valid YAML, including paths with non-ASCII chars.
    extra_paths = runtime / "extra_paths.yaml"
    extra_paths.write_text("aps_development:\n  custom_nodes: " + json.dumps(str(ROOT.parent)) + "\n", encoding="utf-8")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    command = [sys.executable, "-s", str(comfy / "main.py"), "--cpu", "--listen", "127.0.0.1", "--port", str(port),
               "--disable-auto-launch", "--disable-all-custom-nodes", "--whitelist-custom-nodes", ROOT.name,
               "--disable-api-nodes", "--extra-model-paths-config", str(extra_paths),
               "--user-directory", str(runtime / "user"), "--input-directory", str(runtime / "input"),
               "--output-directory", str(runtime / "output"), "--temp-directory", str(runtime / "temp"),
               "--database-url", "sqlite:///:memory:"]
    print(f"Starting isolated CPU ComfyUI at {base}; log: {runtime / 'server.log'}", flush=True)
    process = None
    try:
        with (runtime / "server.log").open("w", encoding="utf-8") as log:
            process = subprocess.Popen(command, cwd=comfy, stdout=log, stderr=subprocess.STDOUT,
                                       env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"},
                                       creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            deadline = time.monotonic() + 120
            while True:
                check(process.poll() is None, "Test ComfyUI exited; inspect server.log")
                try:
                    status, system = request(base, "/system_stats")
                    if status == 200:
                        break
                except (urllib.error.URLError, TimeoutError):
                    pass
                check(time.monotonic() < deadline, "Test ComfyUI startup timed out; inspect server.log")
                time.sleep(0.25)
            print("Registered server is ready; checking queues and native text links.", flush=True)
            evidence = run_checks(base)
            if args.stage3 or args.stage4:
                evidence["stage3"] = run_stage3_checks(base)
                dom_tests = subprocess.run(["node", "--test", str(ROOT / "tests" / "frontend.test.mjs")], cwd=ROOT,
                                          env={**os.environ, "APS_TEST_BASE": base}, capture_output=True,
                                          text=True, encoding="utf-8", timeout=90)
                (runtime / "frontend.tap").write_text(dom_tests.stdout + dom_tests.stderr, encoding="utf-8")
                print(dom_tests.stdout, end="", flush=True)
                dom_tests.check_returncode()
                passed = [line for line in dom_tests.stdout.splitlines() if line.startswith("# pass ")]
                check(len(passed) == 1, "DOM test runner did not report passed groups")
                evidence["stage3"]["dom_test_groups_passed"] = int(passed[0].split()[-1])
            if args.stage4:
                evidence["stage4"] = run_stage4_checks(base)
            evidence.update(plugin_version=aps.__version__, comfy_root=str(comfy),
                            system=system["system"], base_url=base, model_loaded=False)
            atomic_write_json(runtime / "result.json", evidence, backup=False)
            print(f"PASS: evidence saved to {runtime / 'result.json'}", flush=True)
    finally:
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)
            print("Stopped the isolated test server.", flush=True)


if __name__ == "__main__":
    main()
