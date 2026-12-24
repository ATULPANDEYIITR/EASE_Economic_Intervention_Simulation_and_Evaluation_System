import math
import unittest

from ease.models import Scenario, ScenarioError


class ScenarioValidationTests(unittest.TestCase):
    def test_default_scenario_is_valid(self):
        Scenario().validate()

    def test_unknown_field_is_rejected(self):
        with self.assertRaisesRegex(ScenarioError, "Unknown scenario field"):
            Scenario.from_mapping({"populaton": 100})

    def test_population_must_be_positive_integer(self):
        for value in (0, -1, 1.5, True):
            with self.subTest(value=value), self.assertRaises(ScenarioError):
                Scenario.from_mapping({"population": value})

    def test_rates_must_be_between_zero_and_one(self):
        for field, value in (("take_up_rate", -0.1), ("take_up_rate", 1.1),
                             ("administration_rate", 1.01)):
            with self.subTest(field=field, value=value), self.assertRaises(ScenarioError):
                Scenario.from_mapping({field: value})

    def test_non_finite_numbers_are_rejected(self):
        for value in (math.nan, math.inf, -math.inf):
            with self.subTest(value=value), self.assertRaises(ScenarioError):
                Scenario.from_mapping({"mean_income": value})

    def test_json_array_and_null_are_rejected(self):
        for value in (None, [], "scenario"):
            with self.subTest(value=value), self.assertRaises(ScenarioError):
                Scenario.from_mapping(value)

    def test_seed_boundaries_are_valid(self):
        Scenario.from_mapping({"seed": 0})
        Scenario.from_mapping({"seed": 2**32 - 1})

    def test_eligible_share_is_bounded(self):
        Scenario.from_mapping({"eligible_share": 0.0})
        Scenario.from_mapping({"eligible_share": 1.0})
        for value in (-0.01, 1.01, math.inf, math.nan, True):
            with self.subTest(value=value), self.assertRaises(ScenarioError):
                Scenario.from_mapping({"eligible_share": value})

    def test_replication_bounds_are_enforced(self):
        for value in (49, 10_001):
            with self.subTest(value=value), self.assertRaises(ScenarioError):
                Scenario.from_mapping({"replications": value})


if __name__ == "__main__":
    unittest.main()
