import unittest

from ease.engine import (
    _policy_effects, _poverty_metrics, _poverty_profile,
    compare_scenarios, sensitivity_analysis, simulate,
)
from ease.models import Scenario, ScenarioError


class SimulationEngineTests(unittest.TestCase):
    def setUp(self):
        self.scenario = Scenario(replications=100, seed=17)

    def test_seeded_run_is_reproducible(self):
        self.assertEqual(simulate(self.scenario), simulate(self.scenario))

    def test_intervention_does_not_increase_poverty(self):
        summary = simulate(self.scenario)["summary"]
        self.assertLessEqual(
            summary["intervention"]["poverty_rate_pct"]["mean"],
            summary["baseline"]["poverty_rate_pct"]["mean"],
        )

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
        self.assertAlmostEqual(
            result["summary"]["impact"]["poverty_severity_reduction_pp"]["mean"], 0.0
        )

    def test_zero_take_up_has_no_transfer_outlay(self):
        result = simulate(Scenario(take_up_rate=0, income_volatility=0, replications=50))
        impact = result["summary"]["impact"]
        self.assertEqual(impact["transfer_outlay"]["mean"], 0.0)
        self.assertEqual(impact["public_cost"]["mean"], 500_000.0)

    def test_full_take_up_is_deterministic_when_no_income_shock(self):
        result = simulate(Scenario(take_up_rate=1, income_volatility=0, replications=50))
        rates = result["summary"]["impact"]["take_up_rate_pct"]
        self.assertEqual(rates["min"], 100.0)
        self.assertEqual(rates["max"], 100.0)

    def test_zero_income_variance_is_supported(self):
        self.assertEqual(_poverty_metrics(80_000, 0, 100_000)[0], 1.0)
        self.assertAlmostEqual(_poverty_metrics(80_000, 0, 100_000)[1], 0.2)

    def test_transfer_equal_to_or_above_poverty_line_eliminates_recipient_poverty(self):
        self.assertEqual(_poverty_metrics(80_000, 20_000, 100_000, 100_000), (0.0, 0.0))
        self.assertEqual(_poverty_metrics(80_000, 20_000, 100_000, 120_000), (0.0, 0.0))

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
        self.assertAlmostEqual(impact["public_cost"]["mean"], expected_transfer * 1.08 + 500_000)

    def test_results_include_assumptions_samples_and_fgt_metrics(self):
        result = simulate(self.scenario)
        self.assertIn("targeting_rule", result["metadata"])
        self.assertIn("uncertainty_note", result["metadata"])
        self.assertGreater(len(result["samples"]), 0)
        self.assertLessEqual(len(result["samples"]), 120)
        self.assertIn("poverty_severity_pct", result["summary"]["baseline"])

    def test_bottom_income_targeting_reduces_poverty_and_spend(self):
        universal = simulate(Scenario(eligible_share=1, income_volatility=0, replications=50))
        targeted = simulate(Scenario(eligible_share=0.4, income_volatility=0, replications=50))
        ui = universal["summary"]["impact"]
        ti = targeted["summary"]["impact"]
        self.assertLess(ti["transfer_outlay"]["mean"], ui["transfer_outlay"]["mean"])
        self.assertLessEqual(
            ti["poverty_reduction_pp"]["mean"], ui["poverty_reduction_pp"]["mean"]
        )
        self.assertLessEqual(ti["eligible_households"]["mean"], 20_000)

    def test_targeting_zero_means_no_recipients(self):
        result = simulate(Scenario(eligible_share=0, replications=50))
        impact = result["summary"]["impact"]
        self.assertEqual(impact["participating_households"]["mean"], 0)
        self.assertEqual(impact["transfer_outlay"]["mean"], 0)

    def test_fgt_indices_are_ordered(self):
        result = simulate(self.scenario)["summary"]
        for section in ("baseline", "intervention"):
            self.assertGreaterEqual(
                result[section]["poverty_severity_pct"]["mean"], 0.0
            )
            self.assertLessEqual(
                result[section]["poverty_severity_pct"]["mean"],
                result[section]["poverty_gap_pct"]["mean"] + 1e-9,
            )

    def test_deterministic_targeted_group_handles_equal_incomes(self):
        full = _poverty_profile(80_000, 0, 100_000)
        eligible_poor, exits, gap_reduction, severity_reduction, _ = _policy_effects(
            80_000, 0, 100_000, 30_000, 0.25
        )
        self.assertAlmostEqual(eligible_poor, 0.25)
        self.assertGreater(exits, 0)
        self.assertGreater(gap_reduction, 0)
        self.assertGreater(severity_reduction, 0)
        self.assertEqual(full[0], 1.0)

    def test_compare_identifies_pareto_frontier(self):
        result = compare_scenarios([
            {"name": "Universal", "scenario": Scenario(replications=50).to_dict()},
            {"name": "Targeted", "scenario": Scenario(eligible_share=0.4, replications=50).to_dict()},
        ])
        self.assertEqual(len(result["results"]), 2)
        self.assertTrue(result["pareto_frontier"])

    def test_compare_rejects_duplicate_names(self):
        entry = {"name": "Same", "scenario": Scenario(replications=50).to_dict()}
        with self.assertRaises(ScenarioError):
            compare_scenarios([entry, entry])

    def test_compare_requires_common_seed(self):
        with self.assertRaisesRegex(ScenarioError, "same random seed"):
            compare_scenarios([
                {"name": "A", "scenario": Scenario(replications=50, seed=1).to_dict()},
                {"name": "B", "scenario": Scenario(replications=50, seed=2).to_dict()},
            ])

    def test_sensitivity_holds_seed_and_returns_ordered_values(self):
        base = Scenario(replications=50).to_dict()
        result = sensitivity_analysis(base, "transfer_per_household", [10_000, 20_000, 30_000])
        self.assertEqual([row["value"] for row in result["results"]], [10_000, 20_000, 30_000])
        self.assertEqual(result["common_seed"], base["seed"])

    def test_sensitivity_rejects_unapproved_parameter(self):
        with self.assertRaises(ScenarioError):
            sensitivity_analysis(Scenario(replications=50).to_dict(), "population", [10, 20])


if __name__ == "__main__":
    unittest.main()
