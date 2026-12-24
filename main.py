"""Command-line entry point for EASE v2 policy analysis."""

from __future__ import annotations

import argparse
import json
import os
import sys

from ease.engine import compare_scenarios, sensitivity_analysis, simulate
from ease.models import Scenario, ScenarioError
from ease.api import serve


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="EASE: Economic Intervention Simulation and Evaluation System"
    )
    parser.add_argument("--version", action="version", version="EASE 2.0.0")
    commands = parser.add_subparsers(dest="command")

    simulate_parser = commands.add_parser(
        "simulate", help="run a seeded economic intervention simulation"
    )
    simulate_parser.add_argument("--population", type=int, default=50_000)
    simulate_parser.add_argument("--mean-income", type=float, default=180_000.0)
    simulate_parser.add_argument("--income-std-dev", type=float, default=90_000.0)
    simulate_parser.add_argument("--poverty-line", type=float, default=120_000.0)
    simulate_parser.add_argument("--transfer", type=float, default=24_000.0)
    simulate_parser.add_argument("--take-up-rate", type=float, default=0.80)
    simulate_parser.add_argument("--eligible-share", type=float, default=1.0)
    simulate_parser.add_argument("--administration-rate", type=float, default=0.08)
    simulate_parser.add_argument("--fixed-admin-cost", type=float, default=500_000.0)
    simulate_parser.add_argument("--replications", type=int, default=1_000)
    simulate_parser.add_argument("--income-volatility", type=float, default=0.05)
    simulate_parser.add_argument("--uptake-concentration", type=float, default=80.0)
    simulate_parser.add_argument("--seed", type=int, default=42)
    simulate_parser.add_argument("--json", action="store_true", help="print the full result as JSON")

    compare_parser = commands.add_parser(
        "compare", help="compare universal and bottom-income eligibility designs"
    )
    compare_parser.add_argument(
        "--eligible-shares", default="1,0.4,0.2",
        help="comma-separated eligible population shares, e.g. 1,0.4,0.2",
    )
    compare_parser.add_argument("--replications", type=int, default=500)
    compare_parser.add_argument("--seed", type=int, default=42)

    sensitivity_parser = commands.add_parser(
        "sensitivity", help="run one-at-a-time policy parameter sensitivity"
    )
    sensitivity_parser.add_argument(
        "--parameter",
        choices=sorted({
            "transfer_per_household", "take_up_rate",
            "eligible_share", "administration_rate",
        }),
        default="transfer_per_household",
    )
    sensitivity_parser.add_argument("--values", default="12000,24000,36000")
    sensitivity_parser.add_argument("--replications", type=int, default=500)
    sensitivity_parser.add_argument("--seed", type=int, default=42)

    serve_parser = commands.add_parser("serve", help="launch the EASE web dashboard")
    serve_parser.add_argument("--host", default=os.environ.get("EASE_HOST", "127.0.0.1"))
    serve_parser.add_argument("--port", type=int, default=int(os.environ.get("EASE_PORT", "8000")))
    return parser


def _parse_float_list(raw: str, name: str) -> list[float]:
    try:
        values = [float(part.strip()) for part in raw.split(",")]
    except ValueError as exc:
        raise ScenarioError(f"{name} must be a comma-separated list of numbers.") from exc
    if len(values) < 2 or any(not __import__("math").isfinite(value) for value in values):
        raise ScenarioError(f"{name} must contain at least two finite values.")
    return values


def _scenario_from_args(args: argparse.Namespace) -> Scenario:
    return Scenario.from_mapping({
        "population": args.population,
        "mean_income": args.mean_income,
        "income_std_dev": args.income_std_dev,
        "poverty_line": args.poverty_line,
        "transfer_per_household": args.transfer,
        "take_up_rate": args.take_up_rate,
        "eligible_share": args.eligible_share,
        "administration_rate": args.administration_rate,
        "fixed_admin_cost": args.fixed_admin_cost,
        "replications": args.replications,
        "income_volatility": args.income_volatility,
        "uptake_concentration": args.uptake_concentration,
        "seed": args.seed,
    })


def _print_report(result: dict) -> None:
    summary = result["summary"]
    impact = summary["impact"]
    print("EASE 2.0 | Economic Intervention Simulation")
    print("=" * 48)
    print(f"Population:                   {result['scenario']['population']:,} households")
    print(f"Eligible population:          {impact['eligible_households']['mean']:,.0f}")
    print(f"Expected participants:        {impact['participating_households']['mean']:,.0f}")
    print(f"Monte Carlo replications:     {result['metadata']['replications']:,}")
    print(f"Baseline poverty rate:        {summary['baseline']['poverty_rate_pct']['mean']:.2f}%")
    print(f"Intervention poverty rate:    {summary['intervention']['poverty_rate_pct']['mean']:.2f}%")
    print(f"Poverty-rate reduction:       {impact['poverty_reduction_pp']['mean']:.2f} pp")
    print(f"Poverty severity reduction:   {impact['poverty_severity_reduction_pp']['mean']:.3f} pp")
    print(f"Expected public cost:         {impact['public_cost']['mean']:,.2f}")
    print("-" * 48)
    print("Scenario estimates, not forecasts or causal evidence.")


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    command = args.command or "simulate"
    try:
        if command == "serve":
            if not 1 <= args.port <= 65_535:
                parser.error("--port must be between 1 and 65535.")
            serve(args.host, args.port)
            return 0
        if command == "compare":
            shares = _parse_float_list(args.eligible_shares, "Eligible shares")
            base = Scenario.from_mapping({
                "replications": args.replications, "seed": args.seed,
            }).to_dict()
            entries = [
                {"name": f"Eligible {share:.0%}", "scenario": {**base, "eligible_share": share}}
                for share in shares
            ]
            print(json.dumps(compare_scenarios(entries), indent=2, allow_nan=False))
            return 0
        if command == "sensitivity":
            values = _parse_float_list(args.values, "Sensitivity values")
            base = Scenario.from_mapping({
                "replications": args.replications, "seed": args.seed,
            }).to_dict()
            print(json.dumps(
                sensitivity_analysis(base, args.parameter, values),
                indent=2, allow_nan=False,
            ))
            return 0

        scenario = _scenario_from_args(args) if args.command else Scenario()
        result = simulate(scenario)
        if getattr(args, "json", False):
            print(json.dumps(result, indent=2, allow_nan=False))
        else:
            _print_report(result)
        return 0
    except ScenarioError as exc:
        print(f"Invalid analysis: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
