"""Prompt-aware token boundaries shared by schema and serialization."""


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
