import unittest

from ease.engine import _poverty_metrics, simulate
from ease.models import Scenario


class SimulationEngineTests(unittest.TestCase):
    def setUp(self):
        self.scenario = Scenario(replications=100, seed=17)

    def test_seeded_run_is_reproducible(self):
        self.assertEqual(simulate(self.scenario), simulate(self.scenario))

    def test_intervention_does_not_increase_poverty(self):
        result = simulate(self.scenario)
        base = result["summary"]["baseline"]["poverty_rate_pct"]["mean"]
        post = result["summary"]["intervention"]["poverty_rate_pct"]["mean"]
        self.assertLessEqual(post, base)

    def test_zero_transfer_has_zero_poverty_effect(self):
        result = simulate(Scenario(
            transfer_per_household=0, fixed_admin_cost=0,
            administration_rate=0, income_volatility=0, replications=50,
        ))
        self.assertAlmostEqual(
            result["summary"]["impact"]["poverty_reduction_pp"]["mean"], 0.0
        )
        self.assertAlmostEqual(
            result["summary"]["impact"]["poverty_gap_reduction"]["mean"], 0.0
        )

    def test_zero_take_up_has_no_transfer_outlay(self):
        result = simulate(Scenario(take_up_rate=0, income_volatility=0, replications=50))
        self.assertEqual(result["summary"]["impact"]["transfer_outlay"]["mean"], 0.0)
        self.assertEqual(
            result["summary"]["impact"]["public_cost"]["mean"],
            result["scenario"]["fixed_admin_cost"],
        )

    def test_full_take_up_is_deterministic_when_no_income_shock(self):
        result = simulate(Scenario(take_up_rate=1, income_volatility=0, replications=50))
        rates = result["summary"]["impact"]["take_up_rate_pct"]
        self.assertEqual(rates["min"], 100.0)
        self.assertEqual(rates["max"], 100.0)

    def test_zero_income_variance_is_supported(self):
        headcount, gap = _poverty_metrics(80_000, 0, 100_000)
        self.assertEqual(headcount, 1.0)
        self.assertAlmostEqual(gap, 0.2)

    def test_transfer_above_poverty_line_eliminates_recipient_poverty(self):
        headcount, gap = _poverty_metrics(80_000, 20_000, 100_000, 100_000)
        self.assertEqual(headcount, 0.0)
        self.assertEqual(gap, 0.0)

    def test_quantiles_are_ordered(self):
        stats = simulate(self.scenario)["summary"]["impact"]["public_cost"]
        self.assertLessEqual(stats["p05"], stats["median"])
        self.assertLessEqual(stats["median"], stats["p95"])

    def test_accounting_includes_transfer_and_administration(self):
        result = simulate(Scenario(
            income_volatility=0, take_up_rate=1, replications=50, seed=3,
        ))
        impact = result["summary"]["impact"]
        expected_transfer = 50_000 * 24_000
        self.assertAlmostEqual(impact["transfer_outlay"]["mean"], expected_transfer)
        self.assertAlmostEqual(
            impact["public_cost"]["mean"], expected_transfer * 1.08 + 500_000,
        )

    def test_results_include_model_assumptions_and_chart_samples(self):
        result = simulate(self.scenario)
        self.assertIn("uncertainty_note", result["metadata"])
        self.assertIn("interpretation_note", result["metadata"])
        self.assertGreater(len(result["samples"]), 0)
        self.assertLessEqual(len(result["samples"]), 120)


if __name__ == "__main__":
    unittest.main()
