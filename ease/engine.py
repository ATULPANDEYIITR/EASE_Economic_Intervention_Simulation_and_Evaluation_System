"""Reproducible Monte Carlo evaluation of household transfer interventions.

Household income is lognormally distributed. Each replication applies one
economy-wide multiplicative income shock and samples implementation take-up
from a beta distribution. Expected poverty outcomes are calculated analytically
rather than generating synthetic records for every household.
"""

from __future__ import annotations

from math import exp, log, sqrt
import random
from statistics import NormalDist
from typing import Any

from .models import Scenario

NORMAL = NormalDist()


def _below_threshold(mean: float, std_dev: float, threshold: float) -> tuple[float, float]:
    """Return P(Y < threshold) and E[Y * 1(Y < threshold)] for lognormal Y."""
    if threshold <= 0:
        return 0.0, 0.0
    if std_dev <= 1e-12:
        return (1.0, mean) if mean < threshold else (0.0, 0.0)
    variance_ratio = (std_dev / mean) ** 2
    log_variance = log(1.0 + variance_ratio)
    log_sigma = sqrt(log_variance)
    log_mu = log(mean) - log_variance / 2.0
    score = (log(threshold) - log_mu) / log_sigma
    probability = NORMAL.cdf(score)
    truncated_mean = mean * NORMAL.cdf(score - log_sigma)
    return probability, truncated_mean


def _poverty_metrics(
    mean: float, std_dev: float, poverty_line: float, transfer: float = 0.0
) -> tuple[float, float]:
    """Return headcount share and normalized poverty-gap share."""
    effective_line = poverty_line - transfer
    probability, truncated_mean = _below_threshold(mean, std_dev, effective_line)
    gap = max(0.0, (effective_line * probability - truncated_mean) / poverty_line)
    return probability, min(1.0, gap)


def _quantile(sorted_values: list[float], probability: float) -> float:
    """Linearly interpolated sample quantile."""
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


def simulate(scenario: Scenario) -> dict[str, Any]:
    """Run a deterministic, seeded Monte Carlo policy evaluation.

    Percentile ranges describe modelled uncertainty, not empirical confidence
    intervals from observed data.
    """
    scenario.validate()
    rng = random.Random(scenario.seed)
    series: dict[str, list[float]] = {
        key: [] for key in (
            "baseline_poverty_rate_pct", "baseline_poverty_gap_pct",
            "intervention_poverty_rate_pct", "intervention_poverty_gap_pct",
            "poverty_reduction_pp", "relative_poverty_reduction_pct",
            "people_lifted", "poverty_gap_reduction", "transfer_outlay",
            "administration_cost", "public_cost", "take_up_rate_pct",
        )
    }

    for _ in range(scenario.replications):
        shock = (
            exp(rng.gauss(-0.5 * scenario.income_volatility**2, scenario.income_volatility))
            if scenario.income_volatility else 1.0
        )
        mean_income = scenario.mean_income * shock
        income_std_dev = scenario.income_std_dev * shock
        base_headcount, base_gap = _poverty_metrics(
            mean_income, income_std_dev, scenario.poverty_line
        )
        take_up = _sample_take_up(
            rng, scenario.take_up_rate, scenario.uptake_concentration
        )
        recipient_headcount, recipient_gap = _poverty_metrics(
            mean_income, income_std_dev, scenario.poverty_line,
            scenario.transfer_per_household,
        )
        post_headcount = (1.0 - take_up) * base_headcount + take_up * recipient_headcount
        post_gap = (1.0 - take_up) * base_gap + take_up * recipient_gap
        transfer_outlay = scenario.population * take_up * scenario.transfer_per_household
        administration_cost = (
            transfer_outlay * scenario.administration_rate + scenario.fixed_admin_cost
        )
        public_cost = transfer_outlay + administration_cost
        poverty_reduction = max(0.0, base_headcount - post_headcount)
        people_lifted = scenario.population * poverty_reduction
        gap_reduction = max(
            0.0,
            (base_gap - post_gap) * scenario.poverty_line * scenario.population,
        )
        relative_reduction = (
            100.0 * poverty_reduction / base_headcount if base_headcount > 0 else 0.0
        )
        run_values = {
            "baseline_poverty_rate_pct": base_headcount * 100.0,
            "baseline_poverty_gap_pct": base_gap * 100.0,
            "intervention_poverty_rate_pct": post_headcount * 100.0,
            "intervention_poverty_gap_pct": post_gap * 100.0,
            "poverty_reduction_pp": poverty_reduction * 100.0,
            "relative_poverty_reduction_pct": relative_reduction,
            "people_lifted": people_lifted,
            "poverty_gap_reduction": gap_reduction,
            "transfer_outlay": transfer_outlay,
            "administration_cost": administration_cost,
            "public_cost": public_cost,
            "take_up_rate_pct": take_up * 100.0,
        }
        for key, value in run_values.items():
            series[key].append(value)

    summary = {
        "baseline": {
            "poverty_rate_pct": _statistics(series["baseline_poverty_rate_pct"]),
            "poverty_gap_pct": _statistics(series["baseline_poverty_gap_pct"]),
        },
        "intervention": {
            "poverty_rate_pct": _statistics(series["intervention_poverty_rate_pct"]),
            "poverty_gap_pct": _statistics(series["intervention_poverty_gap_pct"]),
        },
        "impact": {
            "poverty_reduction_pp": _statistics(series["poverty_reduction_pp"]),
            "relative_poverty_reduction_pct": _statistics(series["relative_poverty_reduction_pct"]),
            "people_lifted": _statistics(series["people_lifted"]),
            "poverty_gap_reduction": _statistics(series["poverty_gap_reduction"]),
            "transfer_outlay": _statistics(series["transfer_outlay"]),
            "administration_cost": _statistics(series["administration_cost"]),
            "public_cost": _statistics(series["public_cost"]),
            "take_up_rate_pct": _statistics(series["take_up_rate_pct"]),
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
        }
        for index in range(0, scenario.replications, stride)
    ][:120]

    return {
        "schema_version": "1.0",
        "model": "EASE household transfer evaluation",
        "scenario": scenario.to_dict(),
        "metadata": {
            "replications": scenario.replications,
            "seed": scenario.seed,
            "income_distribution": "lognormal",
            "take_up_uncertainty": "beta distribution",
            "income_shock": "mean-preserving lognormal macro shock",
            "uncertainty_note": (
                "Percentile ranges describe modelled scenario uncertainty; "
                "they are not empirical confidence intervals or causal estimates."
            ),
            "interpretation_note": (
                "Results are scenario estimates, not forecasts. Validate inputs "
                "against representative programme and household data before "
                "using them for a public decision."
            ),
        },
        "summary": summary,
        "samples": samples,
    }
