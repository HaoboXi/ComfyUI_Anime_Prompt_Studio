"""Anime Prompt Studio: standalone core and ComfyUI STRING nodes."""

__version__ = "0.4.0rc3"

from .core.engine import GenerationResult, generate_prompt
from .nodes import NODE_CLASS_MAPPINGS, NODE_DISPLAY_NAME_MAPPINGS

WEB_DIRECTORY = "./js"


def _register_host_routes():
    import sys

    host = sys.modules.get("server")
    if host is not None and hasattr(host, "PromptServer") and hasattr(host.PromptServer, "instance"):
        from .api import register_routes

        register_routes(host.PromptServer.instance, __version__)


_register_host_routes()

__all__ = ["GenerationResult", "generate_prompt", "NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS", "WEB_DIRECTORY"]
