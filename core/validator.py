"""Conservative raw-text checks; structured semantic rules arrive in Stage 4."""

from dataclasses import dataclass

from .schema import require, text
from .serializer import deduplicate, split_prompt


@dataclass
class TextValidationResult:
    text: str
    report: list


def validate_prompt_text(value, model_profile="illustrious_xl", auto_fix=False):
    text(value, "text")
    require(model_profile == "illustrious_xl", "unsupported model_profile", "model_profile")
    require(type(auto_fix) is bool, "expected boolean", "auto_fix")
    report = [{"code": "VALIDATION_SCOPE", "severity": "info", "fields": ["text"],
               "message": "Checks syntax and exact duplicates only; semantic rules are not implemented yet.",
               "action": "none", "before": None, "after": None, "resolved": False}]
    tokens = split_prompt(value)
    seen = set()
    duplicate = False
    for token in tokens:
        if token in seen:
            duplicate = True
            report.append({"code": "DUPLICATE_TAG", "severity": "warning", "fields": ["text"],
                           "message": "Exact duplicate tag.", "action": "remove_duplicate" if auto_fix else "none",
                           "before": token, "after": None, "resolved": auto_fix})
        seen.add(token)
    stack, escaped, malformed = [], False, False
    pairs = {")": "(", "]": "[", "}": "{"}
    for char in value:
        if escaped:
            escaped = False
        elif char == "\\":
            escaped = True
        elif char in "([{":
            stack.append(char)
        elif char in pairs:
            if stack and stack[-1] == pairs[char]:
                stack.pop()
            else:
                malformed = True
    if stack or malformed or escaped:
        report.append({"code": "UNBALANCED_SYNTAX", "severity": "warning", "fields": ["text"],
                       "message": "Unbalanced delimiters or trailing escape; kept unchanged.",
                       "action": "preserve", "before": value, "after": None, "resolved": False})
    if not tokens:
        report.append({"code": "EMPTY_PROMPT", "severity": "warning", "fields": ["text"],
                       "message": "Prompt contains no tags or text.", "action": "none",
                       "before": None, "after": None, "resolved": False})
    # Malformed syntax has uncertain token boundaries, so repair nothing.
    if auto_fix and duplicate and not (stack or malformed or escaped):
        value = ", ".join(deduplicate(tokens))
    elif stack or malformed or escaped:
        for item in report:
            if item["code"] == "DUPLICATE_TAG":
                item.update(action="preserve", resolved=False)
    return TextValidationResult(value, report)
