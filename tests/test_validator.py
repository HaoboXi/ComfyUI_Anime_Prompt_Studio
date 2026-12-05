import unittest

from aps.core.schema import ValidationError
from aps.core.serializer import merge_prompt
from aps.core.validator import validate_prompt_text


class TextValidatorTests(unittest.TestCase):
    def test_warning_mode_keeps_original_text(self):
        value = " blue hair,blue hair , natural language "
        result = validate_prompt_text(value)
        self.assertEqual(result.text, value)
        duplicate = next(item for item in result.report if item["code"] == "DUPLICATE_TAG")
        self.assertFalse(duplicate["resolved"])

    def test_safe_fix_removes_only_exact_duplicates(self):
        value = r"blue_hair, blue hair, (blue hair:1.2), character_\(work\), blue hair"
        result = validate_prompt_text(value, auto_fix=True)
        self.assertEqual(result.text, r"blue_hair, blue hair, (blue hair:1.2), character_\(work\)")
        self.assertTrue(next(item for item in result.report if item["code"] == "DUPLICATE_TAG")["resolved"])

    def test_unique_tags_keep_original_format_even_with_fix(self):
        value = "  blue hair,  natural language here  "
        self.assertEqual(validate_prompt_text(value, auto_fix=True).text, value)

    def test_ambiguous_syntax_disables_all_repairs(self):
        value = "sky, sky, (open phrase"
        result = validate_prompt_text(value, auto_fix=True)
        self.assertEqual(result.text, value)
        self.assertIn("UNBALANCED_SYNTAX", [item["code"] for item in result.report])
        self.assertFalse(next(item for item in result.report if item["code"] == "DUPLICATE_TAG")["resolved"])

    def test_escaped_and_nested_weights_are_preserved(self):
        value = r"(red, blue:1.2), heroine_\(work\), [sky, clouds]"
        result = validate_prompt_text(value, auto_fix=True)
        self.assertEqual(result.text, value)
        self.assertNotIn("UNBALANCED_SYNTAX", [item["code"] for item in result.report])

    def test_semantics_not_silently_removed(self):
        value = "solo, 2girls, sitting, running, unknown_tag, A painting of a runner"
        self.assertEqual(validate_prompt_text(value, auto_fix=True).text, value)

    def test_bad_profile_type_and_empty_input(self):
        self.assertIn("EMPTY_PROMPT", [item["code"] for item in validate_prompt_text("").report])
        for args in (("text", "pony", False), ("text", "illustrious_xl", "true"), ([], "illustrious_xl", False)):
            with self.subTest(args=args), self.assertRaises(ValidationError):
                validate_prompt_text(*args)

    def test_merge_modes_and_supplement_priority(self):
        self.assertEqual(merge_prompt("a, b", "b, c", "append"), "a, b, b, c")
        self.assertEqual(merge_prompt("a, b", "b, c", "deduplicate"), "a, b, c")
        self.assertEqual(merge_prompt("a, b", "b, c", "supplement_first"), "b, c, a")
        self.assertEqual(merge_prompt("", "value", "append"), "value")
        with self.assertRaises(ValidationError):
            merge_prompt("a", "b", "invented")
