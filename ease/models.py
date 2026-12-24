"""Input models and validation for the EASE simulation engine."""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields
import math
from typing import Any, Mapping


class ScenarioError(ValueError):
    """Raised when a simulation scenario is invalid."""


@dataclass(frozen=True, slots=True)
class Scenario:
    """A fully specified annual household-level transfer policy scenario."""

    population: int = 50_000
    mean_income: float = 180_000.0
    income_std_dev: float = 90_000.0
    poverty_line: float = 120_000.0
    transfer_per_household: float = 24_000.0
    take_up_rate: float = 0.80
    administration_rate: float = 0.08
    fixed_admin_cost: float = 500_000.0
    replications: int = 1_000
    income_volatility: float = 0.05
    uptake_concentration: float = 80.0
    seed: int = 42

    @classmethod
    def from_mapping(cls, values: Mapping[str, Any]) -> "Scenario":
        """Build a validated scenario from JSON-like input."""
        if not isinstance(values, Mapping):
            raise ScenarioError("Scenario must be a JSON object.")
        allowed = {field.name for field in fields(cls)}
        unknown = sorted(set(values) - allowed)
        if unknown:
            raise ScenarioError(f"Unknown scenario field(s): {', '.join(unknown)}.")
        try:
            scenario = cls(**dict(values))
        except TypeError as exc:
            raise ScenarioError(f"Invalid scenario fields: {exc}") from exc
        scenario.validate()
        return scenario

    def validate(self) -> None:
        """Validate ranges and reject booleans/non-finite numeric values."""
        integer_fields = {
            "population": (1, 2_000_000),
            "replications": (50, 10_000),
            "seed": (0, 2**32 - 1),
        }
        for name, (minimum, maximum) in integer_fields.items():
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int):
                raise ScenarioError(f"{name.replace('_', ' ').capitalize()} must be an integer.")
            if not minimum <= value <= maximum:
                raise ScenarioError(
                    f"{name.replace('_', ' ').capitalize()} must be between "
                    f"{minimum:,} and {maximum:,}."
                )

        numeric_ranges = {
            "mean_income": (0.01, 1_000_000_000_000.0),
            "income_std_dev": (0.0, 1_000_000_000_000.0),
            "poverty_line": (0.01, 1_000_000_000_000.0),
            "transfer_per_household": (0.0, 1_000_000_000_000.0),
            "take_up_rate": (0.0, 1.0),
            "administration_rate": (0.0, 1.0),
            "fixed_admin_cost": (0.0, 1_000_000_000_000_000.0),
            "income_volatility": (0.0, 0.75),
            "uptake_concentration": (2.0, 10_000.0),
        }
        for name, (minimum, maximum) in numeric_ranges.items():
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ScenarioError(f"{name.replace('_', ' ').capitalize()} must be a number.")
            if not math.isfinite(value):
                raise ScenarioError(f"{name.replace('_', ' ').capitalize()} must be finite.")
            if not minimum <= value <= maximum:
                raise ScenarioError(
                    f"{name.replace('_', ' ').capitalize()} must be between "
                    f"{minimum:g} and {maximum:g}."
                )

    def to_dict(self) -> dict[str, int | float]:
        """Return a JSON-serializable copy of the scenario."""
        return asdict(self)
