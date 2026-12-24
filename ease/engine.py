"""Analytical Monte Carlo engine for distributional and fiscal policy evaluation.

Income follows a lognormal distribution. A shared mean-preserving macro shock
and beta-distributed take-up uncertainty are sampled per replication. Poverty
FGT(0), FGT(1), and FGT(2) moments are evaluated analytically, including a
bottom-income eligibility rule. No synthetic household records are generated.
"""

from __future__ import annotations

from math import exp, log, sqrt
import random
from statistics import NormalDist
from typing import Any, Mapping, Sequence

from .models import Scenario, ScenarioError

NORMAL = NormalDist()
SENSITIVITY_PARAMETERS = {
    "transfer_per_household", "take_up_rate", "eligible_share", "administration_rate"
}


def _below_threshold_moments(
    mean: float, std_dev: float, threshold: float
) -> tuple[float, float, float]:
    """Return probability and first two raw truncated moments below threshold."""
    if threshold <= 0.0:
        return 0.0, 0.0, 0.0
    if std_dev <= 1e-12:
        if mean < threshold:
            return 1.0, mean, mean * mean
        return 0.0, 0.0, 0.0

    variance_ratio = (std_dev / mean) ** 2
    log_variance = log(1.0 + variance_ratio)
    log_sigma = sqrt(log_variance)
    log_mu = log(mean) - log_variance / 2.0
    score = (log(threshold) - log_mu) / log_sigma
    probability = NORMAL.cdf(score)
    first = mean * NORMAL.cdf(score - log_sigma)
    second = mean * mean * exp(log_variance) * NORMAL.cdf(score - 2.0 * log_sigma)
    return probability, first, second


def _poverty_profile(
    mean: float, std_dev: float, poverty_line: float
) -> tuple[float, float, float]:
    """Return FGT(0) headcount, FGT(1) gap, and FGT(2) severity."""
    if poverty_line <= 0.0:
        return 0.0, 0.0, 0.0
    probability, first, second = _below_threshold_moments(mean, std_dev, poverty_line)
    line_squared = poverty_line * poverty_line
    gap = (poverty_line * probability - first) / poverty_line
    severity = (
        line_squared * probability - 2.0 * poverty_line * first + second
    ) / line_squared
    return (
        min(1.0, max(0.0, probability)),
        min(1.0, max(0.0, gap)),
        min(1.0, max(0.0, severity)),
    )


def _poverty_metrics(
    mean: float, std_dev: float, poverty_line: float, transfer: float = 0.0
) -> tuple[float, float]:
    """Backward-compatible recipient profile used by the C++ parity tests."""
    profile = _poverty_profile(mean, std_dev, poverty_line - transfer)
    gap = profile[1] * max(0.0, (poverty_line - transfer) / poverty_line)
    return profile[0], gap


def _quantile(sorted_values: list[float], probability: float) -> float:
    if len(sorted_values) == 1:
        return sorted_values[0]
    position = (len(sorted_values) - 1) * probability
    lower = int(position)
    upper = min(lower + 1, len(sorted_values) - 1)
    fraction = position - lower
    return sorted_values[lower] * (1.0 - fraction) + sorted_values[upper] * fraction


def _statistics(values: list[float]) -> dict[str, float]:
    ordered = sorted(values)
    return {
        "mean": sum(ordered) / len(ordered),
        "median": _quantile(ordered, 0.50),
        "p05": _quantile(ordered, 0.05),
        "p95": _quantile(ordered, 0.95),
        "min": ordered[0],
        "max": ordered[-1],
    }


def _sample_take_up(rng: random.Random, expected_rate: float, concentration: float) -> float:
    if expected_rate <= 0.0:
        return 0.0
    if expected_rate >= 1.0:
        return 1.0
    return rng.betavariate(
        expected_rate * concentration,
        (1.0 - expected_rate) * concentration,
    )


def _eligible_cutoff(mean: float, std_dev: float, eligible_share: float) -> float:
    if eligible_share >= 1.0:
        return float("inf")
    if eligible_share <= 0.0:
        return 0.0
    if std_dev <= 1e-12:
        return mean
    variance_ratio = (std_dev / mean) ** 2
    log_variance = log(1.0 + variance_ratio)
    log_sigma = sqrt(log_variance)
    log_mu = log(mean) - log_variance / 2.0
    return exp(log_mu + log_sigma * NORMAL.inv_cdf(eligible_share))


def _eligible_moments(
    mean: float, std_dev: float, threshold: float, eligible_share: float
) -> tuple[float, float, float]:
    """Moments below threshold and inside the bottom-income eligible group."""
    if eligible_share <= 0.0 or threshold <= 0.0:
        return 0.0, 0.0, 0.0
    if std_dev <= 1e-12:
        if mean < threshold:
            return eligible_share, eligible_share * mean, eligible_share * mean * mean
        return 0.0, 0.0, 0.0
    cutoff = _eligible_cutoff(mean, std_dev, eligible_share)
    return _below_threshold_moments(mean, std_dev, min(threshold, cutoff))


def _policy_effects(
    mean: float, std_dev: float, poverty_line: float,
    transfer: float, eligible_share: float,
) -> tuple[float, float, float, float, float]:
    """Return eligible-poor mass, poverty exits, FGT(1) and FGT(2) reductions.

    The eligible group is the bottom eligible_share of the income distribution.
    The first returned value is the share of the total population that is both
    eligible and poor before the transfer.
    """
    if transfer <= 0.0 or eligible_share <= 0.0:
        eligible_poor, _, _ = _eligible_moments(
            mean, std_dev, poverty_line, eligible_share
        )
        return eligible_poor, 0.0, 0.0, 0.0, 0.0

    eligible_poor, first_a, second_a = _eligible_moments(
        mean, std_dev, poverty_line, eligible_share
    )
    post_threshold = max(0.0, poverty_line - transfer)
    remain_poor, first_b, second_b = _eligible_moments(
        mean, std_dev, post_threshold, eligible_share
    )
    exits = max(0.0, eligible_poor - remain_poor)

    line = poverty_line
    gap_reduction = (
        transfer * remain_poor
        + line * (eligible_poor - remain_poor)
        - (first_a - first_b)
    ) / line

    severity_first = (
        transfer * (2.0 * line - transfer) * remain_poor
        - 2.0 * transfer * first_b
    )
    severity_second = (
        line * line * (eligible_poor - remain_poor)
        - 2.0 * line * (first_a - first_b)
        + (second_a - second_b)
    )
    severity_reduction = (severity_first + severity_second) / (line * line)
    return (
        eligible_poor,
        exits,
        min(1.0, max(0.0, gap_reduction)),
        min(1.0, max(0.0, severity_reduction)),
        remain_poor,
    )


def simulate(scenario: Scenario) -> dict[str, Any]:
    """Run seeded Monte Carlo evaluation with universal or bottom-income eligibility."""
    scenario.validate()
    rng = random.Random(scenario.seed)
    keys = (
        "baseline_poverty_rate_pct", "baseline_poverty_gap_pct",
        "baseline_poverty_severity_pct", "intervention_poverty_rate_pct",
        "intervention_poverty_gap_pct", "intervention_poverty_severity_pct",
        "poverty_reduction_pp", "poverty_gap_reduction_pct",
        "poverty_severity_reduction_pp", "relative_poverty_reduction_pct",
        "people_lifted", "poverty_gap_reduction", "transfer_outlay",
        "administration_cost", "public_cost", "take_up_rate_pct",
        "eligible_households", "participating_households",
        "eligible_poor_coverage_pct",
    )
    series: dict[str, list[float]] = {key: [] for key in keys}

    for _ in range(scenario.replications):
        shock = (
            exp(rng.gauss(-0.5 * scenario.income_volatility**2, scenario.income_volatility))
            if scenario.income_volatility else 1.0
        )
        mean_income = scenario.mean_income * shock
        income_std_dev = scenario.income_std_dev * shock
        baseline_headcount, baseline_gap, baseline_severity = _poverty_profile(
            mean_income, income_std_dev, scenario.poverty_line
        )
        take_up = _sample_take_up(rng, scenario.take_up_rate, scenario.uptake_concentration)
        eligible_poor, exits, gap_reduction_per_household, severity_reduction, _ = (
            _policy_effects(
                mean_income, income_std_dev, scenario.poverty_line,
                scenario.transfer_per_household, scenario.eligible_share,
            )
        )

        post_headcount = max(0.0, baseline_headcount - take_up * exits)
        post_gap = max(0.0, baseline_gap - take_up * gap_reduction_per_household)
        post_severity = max(0.0, baseline_severity - take_up * severity_reduction)
        eligible_households = scenario.population * scenario.eligible_share
        participating_households = eligible_households * take_up
        transfer_outlay = participating_households * scenario.transfer_per_household
        administration_cost = (
            transfer_outlay * scenario.administration_rate + scenario.fixed_admin_cost
        )
        public_cost = transfer_outlay + administration_cost
        poverty_reduction = max(0.0, baseline_headcount - post_headcount)
        people_lifted = scenario.population * poverty_reduction
        gap_amount_reduction = (
            max(0.0, baseline_gap - post_gap)
            * scenario.poverty_line * scenario.population
        )
        relative_reduction = (
            100.0 * poverty_reduction / baseline_headcount
            if baseline_headcount > 0.0 else 0.0
        )
        poor_coverage = (
            100.0 * take_up * eligible_poor / baseline_headcount
            if baseline_headcount > 0.0 else 0.0
        )
        values = {
            "baseline_poverty_rate_pct": baseline_headcount * 100.0,
            "baseline_poverty_gap_pct": baseline_gap * 100.0,
            "baseline_poverty_severity_pct": baseline_severity * 100.0,
            "intervention_poverty_rate_pct": post_headcount * 100.0,
            "intervention_poverty_gap_pct": post_gap * 100.0,
            "intervention_poverty_severity_pct": post_severity * 100.0,
            "poverty_reduction_pp": poverty_reduction * 100.0,
            "poverty_gap_reduction_pct": (baseline_gap - post_gap) * 100.0,
            "poverty_severity_reduction_pp": (baseline_severity - post_severity) * 100.0,
            "relative_poverty_reduction_pct": relative_reduction,
            "people_lifted": people_lifted,
            "poverty_gap_reduction": gap_amount_reduction,
            "transfer_outlay": transfer_outlay,
            "administration_cost": administration_cost,
            "public_cost": public_cost,
            "take_up_rate_pct": take_up * 100.0,
            "eligible_households": eligible_households,
            "participating_households": participating_households,
            "eligible_poor_coverage_pct": min(100.0, poor_coverage),
        }
        for key, value in values.items():
            series[key].append(value)

    summary = {
        "baseline": {
            "poverty_rate_pct": _statistics(series["baseline_poverty_rate_pct"]),
            "poverty_gap_pct": _statistics(series["baseline_poverty_gap_pct"]),
            "poverty_severity_pct": _statistics(series["baseline_poverty_severity_pct"]),
        },
        "intervention": {
            "poverty_rate_pct": _statistics(series["intervention_poverty_rate_pct"]),
            "poverty_gap_pct": _statistics(series["intervention_poverty_gap_pct"]),
            "poverty_severity_pct": _statistics(series["intervention_poverty_severity_pct"]),
        },
        "impact": {
            "poverty_reduction_pp": _statistics(series["poverty_reduction_pp"]),
            "poverty_gap_reduction_pct": _statistics(series["poverty_gap_reduction_pct"]),
            "poverty_severity_reduction_pp": _statistics(series["poverty_severity_reduction_pp"]),
            "relative_poverty_reduction_pct": _statistics(series["relative_poverty_reduction_pct"]),
            "people_lifted": _statistics(series["people_lifted"]),
            "poverty_gap_reduction": _statistics(series["poverty_gap_reduction"]),
            "transfer_outlay": _statistics(series["transfer_outlay"]),
            "administration_cost": _statistics(series["administration_cost"]),
            "public_cost": _statistics(series["public_cost"]),
            "take_up_rate_pct": _statistics(series["take_up_rate_pct"]),
            "eligible_households": _statistics(series["eligible_households"]),
            "participating_households": _statistics(series["participating_households"]),
            "eligible_poor_coverage_pct": _statistics(series["eligible_poor_coverage_pct"]),
        },
    }
    mean_gap_reduction = summary["impact"]["poverty_gap_reduction"]["mean"]
    mean_public_cost = summary["impact"]["public_cost"]["mean"]
    mean_people_lifted = summary["impact"]["people_lifted"]["mean"]
    summary["efficiency"] = {
        "cost_per_inr_poverty_gap_closed": (
            mean_public_cost / mean_gap_reduction if mean_gap_reduction > 0 else None
        ),
        "cost_per_person_lifted": (
            mean_public_cost / mean_people_lifted if mean_people_lifted > 0 else None
        ),
    }

    stride = max(1, scenario.replications // 120)
    samples = [
        {
            "baseline_poverty_rate_pct": series["baseline_poverty_rate_pct"][index],
            "intervention_poverty_rate_pct": series["intervention_poverty_rate_pct"][index],
            "public_cost": series["public_cost"][index],
            "take_up_rate_pct": series["take_up_rate_pct"][index],
        }
        for index in range(0, scenario.replications, stride)
    ][:120]
    return {
        "schema_version": "2.0",
        "model": "EASE targeted household transfer evaluation",
        "scenario": scenario.to_dict(),
        "metadata": {
            "replications": scenario.replications,
            "seed": scenario.seed,
            "income_distribution": "lognormal",
            "take_up_uncertainty": "beta distribution",
            "income_shock": "mean-preserving lognormal macro shock",
            "targeting_rule": "eligibility restricted to the lowest-income eligible_share of households",
            "poverty_indices": ["FGT(0) headcount", "FGT(1) poverty gap", "FGT(2) poverty severity"],
            "uncertainty_note": (
                "Percentile ranges describe modelled scenario uncertainty; "
                "they are not empirical confidence intervals or causal estimates."
            ),
            "interpretation_note": (
                "Results are scenario estimates, not forecasts. The targeting rule "
                "assumes perfect income ranking; administrative misclassification, "
                "behavioural response, and general-equilibrium effects are not modelled."
            ),
        },
        "summary": summary,
        "samples": samples,
    }


def compare_scenarios(
    entries: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Compare 2–8 labelled scenarios and identify the cost-impact Pareto frontier."""
    if not isinstance(entries, (list, tuple)) or not 2 <= len(entries) <= 8:
        raise ScenarioError("Provide between 2 and 8 policy scenarios for comparison.")
    rows: list[dict[str, Any]] = []
    names: set[str] = set()
    common_seed: int | None = None
    for entry in entries:
        if not isinstance(entry, Mapping) or set(entry) != {"name", "scenario"}:
            raise ScenarioError("Each comparison entry must contain only name and scenario.")
        name = entry["name"]
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 60:
            raise ScenarioError("Each scenario name must contain 1 to 60 characters.")
        name = name.strip()
        if name in names:
            raise ScenarioError(f"Duplicate scenario name: {name}.")
        names.add(name)
        scenario = Scenario.from_mapping(entry["scenario"])
        if common_seed is None:
            common_seed = scenario.seed
        elif scenario.seed != common_seed:
            raise ScenarioError("All comparison scenarios must use the same random seed.")
        result = simulate(scenario)
        impact = result["summary"]["impact"]
        rows.append({
            "name": name,
            "scenario": scenario.to_dict(),
            "summary": result["summary"],
            "metrics": {
                "poverty_reduction_pp": impact["poverty_reduction_pp"]["mean"],
                "public_cost": impact["public_cost"]["mean"],
                "people_lifted": impact["people_lifted"]["mean"],
                "cost_per_person_lifted": result["summary"]["efficiency"]["cost_per_person_lifted"],
            },
        })

    frontier = []
    for candidate in rows:
        cost = candidate["metrics"]["public_cost"]
        effect = candidate["metrics"]["poverty_reduction_pp"]
        dominated = any(
            other is not candidate
            and other["metrics"]["public_cost"] <= cost
            and other["metrics"]["poverty_reduction_pp"] >= effect
            and (
                other["metrics"]["public_cost"] < cost
                or other["metrics"]["poverty_reduction_pp"] > effect
            )
            for other in rows
        )
        if not dominated:
            frontier.append(candidate["name"])
    ranked = sorted(
        rows,
        key=lambda row: (
            float("inf") if row["metrics"]["cost_per_person_lifted"] is None
            else row["metrics"]["cost_per_person_lifted"]
        ),
    )
    return {
        "schema_version": "1.0",
        "common_seed": common_seed,
        "results": rows,
        "pareto_frontier": frontier,
        "ranked_by_cost_per_person_lifted": [
            row["name"] for row in ranked
            if row["metrics"]["cost_per_person_lifted"] is not None
        ],
        "interpretation_note": (
            "The frontier compares modelled mean public cost with mean poverty "
            "headcount reduction. It is a decision aid, not a recommendation or "
            "proof of causal programme effectiveness."
        ),
    }


def sensitivity_analysis(
    base_scenario: Mapping[str, Any], parameter: str, values: Sequence[float]
) -> dict[str, Any]:
    """Run bounded one-at-a-time sensitivity analysis with common random seeds."""
    if parameter not in SENSITIVITY_PARAMETERS:
        raise ScenarioError(
            "Sensitivity parameter must be one of: "
            + ", ".join(sorted(SENSITIVITY_PARAMETERS)) + "."
        )
    if not isinstance(values, (list, tuple)) or not 2 <= len(values) <= 12:
        raise ScenarioError("Provide between 2 and 12 sensitivity values.")
    if any(
        isinstance(value, bool) or not isinstance(value, (int, float))
        for value in values
    ):
        raise ScenarioError("Sensitivity values must be finite numbers.")
    numeric_values = [float(value) for value in values]
    if any(not __import__("math").isfinite(value) for value in numeric_values):
        raise ScenarioError("Sensitivity values must be finite numbers.")
    if numeric_values != sorted(numeric_values) or len(set(numeric_values)) != len(numeric_values):
        raise ScenarioError("Sensitivity values must be unique and ascending.")

    base = Scenario.from_mapping(base_scenario)
    rows = []
    for value in numeric_values:
        scenario_values = base.to_dict()
        scenario_values[parameter] = value
        scenario = Scenario.from_mapping(scenario_values)
        summary = simulate(scenario)["summary"]
        rows.append({
            "value": value,
            "poverty_reduction_pp": summary["impact"]["poverty_reduction_pp"]["mean"],
            "poverty_gap_reduction_pct": summary["impact"]["poverty_gap_reduction_pct"]["mean"],
            "poverty_severity_reduction_pp": summary["impact"]["poverty_severity_reduction_pp"]["mean"],
            "public_cost": summary["impact"]["public_cost"]["mean"],
            "people_lifted": summary["impact"]["people_lifted"]["mean"],
        })
    return {
        "schema_version": "1.0",
        "parameter": parameter,
        "common_seed": base.seed,
        "results": rows,
        "interpretation_note": (
            "One parameter varies at a time. All other inputs and the random seed "
            "are held fixed. The analysis does not measure parameter interactions."
        ),
    }
