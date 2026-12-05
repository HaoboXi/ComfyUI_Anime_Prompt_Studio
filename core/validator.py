"""Raw text checks and non-destructive semantic advisories for unknown scope."""

from dataclasses import dataclass

from .schema import require, text
from .serializer import deduplicate, split_prompt
from .catalog import Catalog
from .rules import RuleSet
from .semantic import local_known_tags, tag_key


@dataclass
class TextValidationResult:
    text: str
    report: list


def validate_prompt_text(value, model_profile="illustrious_xl", auto_fix=False, *, catalog=None, rules=None):
    text(value, "text")
    require(model_profile == "illustrious_xl", "unsupported model_profile", "model_profile")
    require(type(auto_fix) is bool, "expected boolean", "auto_fix")
    report = [{"code": "VALIDATION_SCOPE", "severity": "info", "fields": ["text"],
               "message": "Raw text has no subject/slot/time scope. Semantic matches are advisory; only exact duplicates may be repaired.",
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
    rules = rules or RuleSet.load()
    catalog = catalog or Catalog.load()
    known = local_known_tags(catalog, rules)
    keys = {tag_key(token) for token in tokens}
    for rule in rules.data.get("exclusive_groups", []):
        # Clothing groups must be explicitly declared and cannot be inferred
        # from two words in an arbitrary raw prompt.
        if rule.get("explicit_only"):
            continue
        present = [name for name, aliases in rule["members"].items() if keys.intersection(aliases)]
        if len(present) > 1:
            report.append({"code": "POTENTIAL_CONFLICT", "rule_id": rule["id"], "severity": "warning", "fields": ["text"],
                           "message": "Potential conflict if these tags describe the same subject, time and exclusive slot; raw text is preserved.",
                           "action": "preserve", "before": present, "after": None, "resolved": False})
    for rule in rules.data.get("incompatibilities", []):
        if keys.intersection(rule["left"]["tags"]) and keys.intersection(rule["right"]["tags"]):
            report.append({"code": "POTENTIAL_CONFLICT", "rule_id": rule["id"], "severity": "warning", "fields": ["text"],
                           "message": "Potential conflict; raw prompt lacks structured scope and is preserved.",
                           "action": "preserve", "before": None, "after": None, "resolved": False})
    for token in deduplicate(tokens):
        if tag_key(token) not in known:
            report.append({"code": "UNKNOWN_TAG", "severity": "info", "fields": ["text"],
                           "message": "Not in the local catalog/rules; may be valid. Preserved.",
                           "action": "preserve", "before": token, "after": None, "resolved": False})
    return TextValidationResult(value, report)
