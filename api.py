"""ComfyUI PromptServer routes. Imported only by the host, never the offline core."""

import asyncio
from functools import wraps
import logging
from pathlib import Path

from aiohttp import web

from .config import COLLECTIONS
from .core.catalog import Catalog
from .core.engine import generate_prompt
from .core.library import UserLibrary
from .core.schema import ValidationError, config_with_overrides, integer, object_value, require
from .core.storage import parse_json
from .core.validator import validate_prompt_text
from .core.rules import RuleSet
from .core.semantic import local_known_tags, validate_records

MAX_BODY = 256 * 1024
LOGGER = logging.getLogger(__name__)


async def body_json(request, allowed, required=()):
    require(request.content_type == "application/json", "Content-Type must be application/json", code="UNSUPPORTED_MEDIA_TYPE")
    if request.content_length is not None:
        require(request.content_length <= MAX_BODY, "request exceeds 256 KiB", code="BODY_TOO_LARGE")
    chunks, size = [], 0
    async for chunk in request.content.iter_chunked(16384):
        size += len(chunk)
        require(size <= MAX_BODY, "request exceeds 256 KiB", code="BODY_TOO_LARGE")
        chunks.append(chunk)
    try:
        value = parse_json(b"".join(chunks).decode("utf-8"), "body")
    except UnicodeError as exc:
        raise ValidationError("body must be UTF-8", "body") from exc
    object_value(value, "body")
    require(set(value) <= set(allowed), "unknown request fields", "body")
    require(set(required) <= set(value), "missing request fields", "body")
    return value


def endpoint(handler):
    @wraps(handler)
    async def wrapped(request):
        try:
            data = await handler(request)
            return web.json_response({"ok": True, "data": data})
        except ValidationError as exc:
            status = {"REVISION_CONFLICT": 409, "BODY_TOO_LARGE": 413, "UNSUPPORTED_MEDIA_TYPE": 415,
                      "MISSING_REFERENCE": 404, "UNSUPPORTED_VERSION": 422, "UNKNOWN_USER": 403, "INVALID_RULES": 500}.get(exc.code, 400)
            return web.json_response({"ok": False, "error": {"code": exc.code, "message": str(exc), "field": exc.field}}, status=status)
        except Exception:
            LOGGER.exception("APS request failed")
            return web.json_response({"ok": False, "error": {"code": "INTERNAL_ERROR", "message": "APS request failed; inspect server log."}}, status=500)
    return wrapped


def register_routes(server, plugin_version):
    if getattr(server, "_aps_routes_registered", False):
        raise RuntimeError("APS routes already registered; duplicate plugin installation")
    require(not any(route.path.startswith("/aps/v1/") for route in server.routes), "APS route prefix already in use")
    routes = server.routes

    def library(request):
        manager = server.user_manager
        if hasattr(manager, "get_request_user_filepath"):
            try:
                root = manager.get_request_user_filepath(request, "aps", create_dir=False)
            except KeyError as exc:
                raise ValidationError("Unknown user", code="UNKNOWN_USER") from exc
            require(root is not None, "user data root unavailable")
        else:
            root = Path.home() / ".anime_prompt_studio"
        return UserLibrary(root)

    @routes.get("/aps/v1/health")
    @endpoint
    async def health(request):
        return {"plugin_version": plugin_version, "schema_version": 1, "profiles": ["illustrious_xl"],
                "storage_mode": "comfy_user" if hasattr(server.user_manager, "get_request_user_filepath") else "single_user_fallback",
                "catalog_mode": "builtin", "semantic_validation": "scoped_rules_raw_text_advisory"}

    @routes.get("/aps/v1/profiles")
    @endpoint
    async def profiles(request):
        return [Catalog.load().profile]

    @routes.get("/aps/v1/catalog")
    @endpoint
    async def catalog(request):
        require(set(request.query) <= {"category", "q", "offset", "limit"}, "unknown query parameters")
        category = request.query.get("category", "character")
        require(category in COLLECTIONS, "unknown category", "category")
        q = request.query.get("q", "").casefold()
        require(len(q) <= 256, "search too long", "q")
        for key in ("offset", "limit"):
            require(request.query.get(key, "0" if key == "offset" else "200").isascii()
                    and request.query.get(key, "0" if key == "offset" else "200").isdecimal(), "expected nonnegative integer", key)
        require(all(len(request.query.get(key, "0")) <= 6 for key in ("offset", "limit")), "query number too large")
        offset, limit = int(request.query.get("offset", 0)), int(request.query.get("limit", 200))
        integer(offset, "offset", 0, 100000)
        integer(limit, "limit", 1, 200)
        data = Catalog.load()
        entries = [item for item in data.entries(category) if item["enabled"] and
                   (not q or q in str(item).casefold())]
        return {"entries": entries[offset:offset + limit], "total": len(entries), "catalog_digest": data.digest}

    @routes.post("/aps/v1/generate")
    @endpoint
    async def generate(request):
        body = await body_json(request, ("config", "model_profile", "seed", "operation"), ("config",))
        config = object_value(body["config"], "config")
        config = config_with_overrides(config, body.get("model_profile", config.get("model_profile", "illustrious_xl")),
                                       body.get("seed", config.get("seed", 0)))
        operation = body.get("operation")
        if operation == {"type": "generate"}:
            operation = None
        result = await asyncio.to_thread(generate_prompt, config, operation=operation)
        return result.to_dict()

    @routes.get("/aps/v1/presets")
    @endpoint
    async def presets(request):
        return await asyncio.to_thread(library(request).presets)

    @routes.post("/aps/v1/presets/save")
    @endpoint
    async def save_preset(request):
        body = await body_json(request, ("id", "name", "config", "expected_revision"), ("id", "name", "config", "expected_revision"))
        return await asyncio.to_thread(library(request).save_preset, body["id"], body["name"], body["config"], body["expected_revision"])

    @routes.post("/aps/v1/presets/delete")
    @endpoint
    async def delete_preset(request):
        body = await body_json(request, ("id", "expected_revision"), ("id", "expected_revision"))
        return {"deleted_id": await asyncio.to_thread(library(request).delete_preset, body["id"], body["expected_revision"])}

    @routes.get("/aps/v1/favorites")
    @endpoint
    async def favorites(request):
        return await asyncio.to_thread(library(request).favorites)

    @routes.post("/aps/v1/favorites/toggle")
    @endpoint
    async def toggle_favorite(request):
        body = await body_json(request, ("category", "id", "expected_revision"), ("category", "id", "expected_revision"))
        return await asyncio.to_thread(library(request).toggle_favorite, body["category"], body["id"], body["expected_revision"])

    @routes.post("/aps/v1/validate")
    @endpoint
    async def validate(request):
        body = await body_json(request, ("text", "records", "model_profile", "auto_fix", "mode", "decisions", "required_fields"))
        require(("text" in body) != ("records" in body), "supply exactly one of text or records")
        require(body.get("model_profile", "illustrious_xl") == "illustrious_xl", "unsupported model_profile", "model_profile")
        if "records" in body:
            require("auto_fix" not in body, "structured validation uses mode, not auto_fix")
            rules, catalog = RuleSet.load(), Catalog.load()
            result = await asyncio.to_thread(validate_records, body["records"], mode=body.get("mode", "warn"), decisions=body.get("decisions"),
                                             required_fields=body.get("required_fields", []), rules=rules,
                                             known_tags=local_known_tags(catalog, rules))
            return {"records": result.records, "report": result.report, "rules_digest": result.rules_digest}
        require(not any(key in body for key in ("mode", "decisions", "required_fields")), "raw text uses auto_fix; scoped repair requires records")
        result = validate_prompt_text(body["text"], body.get("model_profile", "illustrious_xl"), body.get("auto_fix", False))
        return {"text": result.text, "report": result.report}

    server._aps_routes_registered = True
