import unittest

from aps.core.serializer import serialize, split_prompt


class SerializerTests(unittest.TestCase):
    def test_nested_syntax_and_escaped_commas_are_not_split(self):
        text = r"(red, blue:1.2), [sky, clouds], tag\,withcomma, character_\(work\)"
        self.assertEqual(len(split_prompt(text)), 4)
        self.assertEqual(serialize([text]), text)

    def test_only_exact_tags_are_deduplicated(self):
        self.assertEqual(serialize([" blue_hair, blue hair, Blue hair, blue_hair", "(blue hair:1.2)"]),
                         "blue_hair, blue hair, Blue hair, (blue hair:1.2)")

    def test_natural_language_and_unbalanced_input_preserved(self):
        self.assertEqual(serialize(["A traveler watches the sky", "(open, phrase"]),
                         "A traveler watches the sky, (open, phrase")

    def test_empty_values(self):
        self.assertEqual(serialize(["", " , , "]), "")
