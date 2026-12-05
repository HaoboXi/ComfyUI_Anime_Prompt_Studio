"""Prompt-aware splitting and exact stable deduplication."""

from .schema import require, text


def split_prompt(value):
    chunks, current, stack = [], [], []
    escaped = False
    pairs = {")": "(", "]": "[", "}": "{"}
    for char in value:
        if escaped:
            current.append(char)
            escaped = False
            continue
        if char == "\\":
            current.append(char)
            escaped = True
            continue
        if char in "([{":
            stack.append(char)
        elif char in pairs and stack and stack[-1] == pairs[char]:
            stack.pop()
        if char == "," and not stack:
            if "".join(current).strip():
                chunks.append("".join(current).strip())
            current = []
        else:
            current.append(char)
    if "".join(current).strip():
        chunks.append("".join(current).strip())
    return chunks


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
