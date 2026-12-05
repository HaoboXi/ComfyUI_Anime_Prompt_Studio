"""Prompt-aware splitting and exact stable deduplication."""

from .schema import require, text
from .tokens import split_prompt


def deduplicate(values):
    seen, result = set(), []
    for value in values:
        value = value.strip()
        if value and value not in seen:
            seen.add(value)
            result.append(value)
    return result


def serialize(values):
    return ", ".join(deduplicate(tag for value in values for tag in split_prompt(value)))


def merge_prompt(main, supplement, mode="deduplicate"):
    text(main, "main")
    text(supplement, "supplement")
    require(mode in ("append", "deduplicate", "supplement_first"), "unknown merge mode", "mode")
    if mode == "append":
        return ", ".join(value.strip() for value in (main, supplement) if value.strip())
    return serialize((supplement, main) if mode == "supplement_first" else (main, supplement))
