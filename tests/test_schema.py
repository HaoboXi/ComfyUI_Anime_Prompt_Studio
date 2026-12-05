import unittest

from aps.core.schema import ValidationError, normalize_config, validate_profile
from aps.core.catalog import Catalog


class SchemaTests(unittest.TestCase):
    def test_bad_inputs_are_clear_validation_errors(self):
        cases = [None, [], {"seed": True}, {"seed": 2**53}, {"seed": -2}, {"seed": 0.5},
                 {"schema_version": True}, {"unknown": 1}, {"user_positive": ["x"]},
                 {"category_weights": {"pose": float("nan")}}, {"field_weights": {"pose": True}},
                 {"category_weights": {"pose": 1.1}}, {"candidate_weights": {"pose": {"a": float("inf")}}},
                 {"candidate_weights": {"pose": {"a": 10**1000}}}, {"locked_fields": [{}]},
                 {"reroll_counters": {"pose": -1}}, {"selections": {"missing": {"mode": "random"}}},
                 {"selections": {"pose": {"mode": "selected", "ids": [{}]}}},
                 {"binding": {"appearance": "invented"}}, {"validation_mode": "auto_fix"},
                 {"manual_overrides": {"positive": False}}, {"user_negative": "x" * 32769}, {"user_positive": "\ud800"}]
        for value in cases:
            with self.subTest(value=str(value)[:100]), self.assertRaises(ValidationError):
                normalize_config(value)

    def test_snapshot_scope_is_validated(self):
        snapshot = {"ids": [], "source": "manual", "tags": [
            {"text": "standing", "field_id": "expression", "section": "body", "source": "manual",
             "locked": False, "subject_id": "subject_1", "moment_id": "moment_1"}]}
        with self.assertRaisesRegex(ValidationError, "scope"):
            normalize_config({"resolved_values": {"pose": snapshot}})

    def test_invalid_profile_order_is_rejected(self):
        profile = Catalog.load().profile
        profile["positive_order"][0] = []
        with self.assertRaises(ValidationError):
            validate_profile(profile)
