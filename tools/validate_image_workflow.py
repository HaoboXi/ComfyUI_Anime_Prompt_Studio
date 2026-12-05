"""Prepare or run same-prompt APS/native image validation in an isolated ComfyUI.

Use the ComfyUI Python. Model names must already be advertised by the source server.
This creates a fresh workflow; it never migrates or guesses the missing original.
"""

import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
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

from aps.core.schema import require
from aps.core.storage import atomic_write_json
from aps.integration.workflows import build_validation_workflows


def request(base, path, body=None):
    req = urllib.request.Request(base + path, data=None if body is None else json.dumps(body, allow_nan=False).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as exc:
        return exc.code, json.load(exc)


def check_idle(base):
    status, queue = request(base, "/queue")
    require(status == 200 and not queue["queue_running"] and not queue["queue_pending"], "source ComfyUI queue is busy; isolated validation cannot continue")


def queue_image(base, primary, prompt, canvas, timeout):
    status, submitted = request(base, "/prompt", {"prompt": prompt, "extra_data": {"extra_pnginfo": {"workflow": canvas,
                                                   "aps_validation": "Independent native-default same-prompt parity test; not original fused comparison."}}})
    require(status == 200, f"image graph rejected: {submitted}")
    prompt_id, started, next_update = submitted["prompt_id"], time.monotonic(), 0
    while time.monotonic() - started < timeout:
        _, history = request(base, f"/history/{prompt_id}")
        if prompt_id in history:
            record = history[prompt_id]
            require(record["status"]["status_str"] == "success", f"image execution failed: {record['status']}")
            return record, round(time.monotonic() - started, 3)
        elapsed = time.monotonic() - started
        if elapsed >= next_update:
            check_idle(primary)  # Stop our process if the user's main server becomes active.
            print(f"Waiting for image {prompt_id}: {int(elapsed)}s", flush=True)
            next_update = elapsed + 10
        time.sleep(1)
    raise TimeoutError(f"Image prompt {prompt_id} exceeded {timeout} seconds")


def image_paths(history, output):
    images = history.get("outputs", {}).get("8", {}).get("images", [])
    require(len(images) == 1, "expected one SaveImage output")
    result = []
    for image in images:
        require(image["type"] == "output", "unexpected image storage type")
        path = (output / image.get("subfolder", "") / image["filename"]).resolve()
        require(path.is_relative_to(output.resolve()) and path.is_file(), "image path outside isolated output or missing")
        result.append(path)
    return result


def inspect_images(first, second, parameters):
    from PIL import Image, ImageChops, ImageStat

    evidence = []
    pixels = []
    for path in (first, second):
        with Image.open(path) as image:
            require(image.size == (parameters["width"], parameters["height"]), "render dimensions differ from native defaults")
            require("prompt" in image.info and "workflow" in image.info, "workflow/prompt missing from PNG metadata")
            rgb = image.convert("RGB")
            extrema = rgb.getextrema()
            require(any(low != high for low, high in extrema), "rendered image is constant")
            pixels.append(rgb.copy())
            evidence.append({"file": str(path.relative_to(ROOT)), "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                             "width": image.width, "height": image.height, "extrema": extrema,
                             "png_prompt_node_count": len(json.loads(image.info["prompt"])),
                             "png_canvas_node_count": len(json.loads(image.info["workflow"])["nodes"])})
    difference = ImageChops.difference(pixels[0], pixels[1])
    return {"images": evidence, "pixel_identical": difference.getbbox() is None,
            "mean_absolute_rgb_difference": ImageStat.Stat(difference).mean,
            "interpretation": "Same prompts and sampling inputs test integration parity; no claim of quality improvement."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--comfy-root", type=Path, required=True)
    parser.add_argument("--source-url", default="http://127.0.0.1:8188")
    parser.add_argument("--checkpoint", required=True)
    parser.add_argument("--lora", required=True)
    parser.add_argument("--run", action="store_true", help="actually load the existing models and render two images")
    parser.add_argument("--timeout", type=int, default=600, help="seconds per image")
    parser.add_argument("--backend", choices=("same_as_source", "controlled"), default="same_as_source",
                        help="controlled uses deterministic PyTorch attention and disables dynamic VRAM in the test process only")
    args = parser.parse_args()
    comfy = args.comfy_root.resolve()
    require((comfy / "main.py").is_file(), "ComfyUI main.py not found")
    check_idle(args.source_url)
    status, source_info = request(args.source_url, "/object_info")
    require(status == 200, "cannot inspect source node definitions")
    # APS isn't installed in the user's live server; provide its public schema
    # for preparation, then rebuild against the actual isolated server below.
    for node_id, cls in aps.NODE_CLASS_MAPPINGS.items():
        inputs = cls.INPUT_TYPES()
        source_info[node_id] = {"input": inputs, "input_order": {"required": list(inputs["required"])},
                                "output": list(cls.RETURN_TYPES), "output_name": list(cls.RETURN_NAMES)}
    bundle = build_validation_workflows(source_info, args.checkpoint, args.lora)
    run_id = uuid.uuid4().hex[:10]
    destination = ROOT / "workflows" / f"validation_{run_id}"
    destination.mkdir(parents=True, exist_ok=False)
    runtime = ROOT / ".runtime" / f"stage5_{run_id}"
    for name in ("user", "input", "temp"):
        (runtime / name).mkdir(parents=True, exist_ok=True)
    output = destination / "images"
    output.mkdir()

    def save_bundle(value):
        for key, filename in (("aps_api", "APS_API.json"), ("native_api", "Native_API.json"),
                              ("aps_canvas", "APS_Workflow.json"), ("native_canvas", "Native_Workflow.json"),
                              ("generation", "Generation.json"), ("parameters", "Parameters.json")):
            atomic_write_json(destination / filename, value[key], backup=False)

    save_bundle(bundle)
    print(f"Prepared fresh independent workflows in {destination}", flush=True)
    print(f"Native defaults: {bundle['parameters']}", flush=True)
    if not args.run:
        print("Preparation only; no models loaded. Use --run for actual images.", flush=True)
        return
    _, source_stats = request(args.source_url, "/system_stats")
    devices = source_stats.get("devices", [])
    require(any(device.get("type") == "cuda" for device in devices), "CUDA validation requires an available CUDA device")
    require(all(device.get("torch_vram_total", 0) == 0 for device in devices), "main server still owns loaded model memory; no models were unloaded")
    extra_paths = runtime / "extra_paths.yaml"
    extra_paths.write_text("aps_validation:\n  custom_nodes: " + json.dumps(str(ROOT.parent)) + "\n", encoding="utf-8")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0)); port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    command = [sys.executable, "-s", str(comfy / "main.py"), "--listen", "127.0.0.1", "--port", str(port),
               "--disable-auto-launch", "--disable-all-custom-nodes", "--whitelist-custom-nodes", ROOT.name,
               "--disable-api-nodes", "--extra-model-paths-config", str(extra_paths),
               "--user-directory", str(runtime / "user"), "--input-directory", str(runtime / "input"),
               "--output-directory", str(output), "--temp-directory", str(runtime / "temp"), "--database-url", "sqlite:///:memory:"]
    if args.backend == "controlled":
        command.extend(["--deterministic", "--use-pytorch-cross-attention", "--disable-dynamic-vram"])
    elif "--use-sage-attention" in source_stats["system"]["argv"]:
        command.append("--use-sage-attention")
    process = None
    evidence = {"plugin_version": aps.__version__, "started_utc": datetime.now(timezone.utc).isoformat(),
                "source_url": args.source_url, "test_url": base, "original_workflow_available": False,
                "comparison_scope": bundle["comparison_scope"], "parameters": bundle["parameters"], "backend": args.backend, "success": False}
    try:
        with (runtime / "server.log").open("w", encoding="utf-8") as log:
            process = subprocess.Popen(command, cwd=comfy, stdout=log, stderr=subprocess.STDOUT,
                                       env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"},
                                       creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            deadline = time.monotonic() + 120
            while True:
                require(process.poll() is None, "validation ComfyUI exited; inspect stage5 server.log")
                try:
                    status, system = request(base, "/system_stats")
                    if status == 200:
                        break
                except (urllib.error.URLError, TimeoutError):
                    pass
                require(time.monotonic() < deadline, "validation server startup timed out")
                time.sleep(0.25)
            _, actual_info = request(base, "/object_info")
            observed = build_validation_workflows(actual_info, args.checkpoint, args.lora)
            require(observed["parameters"] == bundle["parameters"], "source and validation node defaults differ")
            bundle = observed
            save_bundle(bundle)
            evidence["system"] = system
            results, paths = {}, {}
            for variant in ("aps", "native"):
                check_idle(args.source_url)
                print(f"Rendering {variant} with existing Illustrious + HSR LoRA", flush=True)
                history, seconds = queue_image(base, args.source_url, bundle[f"{variant}_api"], bundle[f"{variant}_canvas"], args.timeout)
                atomic_write_json(destination / f"{variant}_history.json", history, backup=False)
                check_positive = history["outputs"]["10"]["text"][0]
                check_negative = history["outputs"]["11"]["text"][0]
                require(check_positive == bundle["generation"]["positive"] and check_negative == bundle["generation"]["negative"], "queued prompts differ from recorded generation")
                cached = {node for event, payload in history["status"]["messages"] if event == "execution_cached" for node in payload["nodes"]}
                require("6" not in cached, "sampler was cached; independent image execution not verified")
                paths[variant] = image_paths(history, output)[0]
                results[variant] = {"prompt_id": history["prompt"][1], "seconds": seconds, "sampler_executed": True,
                                    "clip_encoding_executed": all(node not in cached for node in ("3", "4")), "cached_nodes": sorted(cached)}
                print(f"Saved {variant}: {paths[variant]}", flush=True)
            evidence.update(success=True, executions=results, prompts_equal=True,
                            protected_nodes_equal=all(bundle["aps_api"][node_id] == bundle["native_api"][node_id] for node_id in bundle["preserved_node_ids"]),
                            image_comparison=inspect_images(paths["aps"], paths["native"], bundle["parameters"]))
    except Exception as exc:
        evidence["error"] = str(exc)
        raise
    finally:
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill(); process.wait(timeout=10)
        evidence["test_server_stopped"] = process is None or process.poll() is not None
        evidence["log"] = str((runtime / "server.log").relative_to(ROOT))
        atomic_write_json(destination / "Result.json", evidence, backup=False)
        print(f"Validation evidence: {destination / 'Result.json'}; isolated process stopped", flush=True)


if __name__ == "__main__":
    main()
