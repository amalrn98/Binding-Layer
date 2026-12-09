"""Typed interface of the binding layer (Principle 1).

Everything that crosses the binding layer is one of these types. Free text and
raw embeddings do not cross the boundary: a scene is a set of named quantities
with units and provenance, and it is validated before any engine runs it.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

# Units the engines understand. A quantity in any other unit is rejected.
ALLOWED_UNITS = {"kg", "kN", "m", "m/s", "min", "bool", "1"}


class SchemaError(ValueError):
    """Raised when something tries to cross the boundary in an invalid form."""


@dataclass(frozen=True)
class Source:
    """Where a value came from.

    ``origin`` is the root of the value's lineage. Two sources with the same
    origin are not independent, even if they have different names (Figure 8b).
    """

    name: str
    origin: str


@dataclass(frozen=True)
class Quantity:
    value: float
    unit: str
    source: Source

    def __post_init__(self) -> None:
        if self.unit not in ALLOWED_UNITS:
            raise SchemaError(f"unit {self.unit!r} is not allowed")
        if not isinstance(self.value, (int, float, bool)):
            raise SchemaError(f"value {self.value!r} is not numeric")


@dataclass(frozen=True)
class Proposal:
    """A candidate plan from the reasoner, with the reasoner's own prediction."""

    id: str
    description: str
    predicted_success: bool


@dataclass(frozen=True)
class FrameDisclosure:
    """Which reference variables the synthesizer included and left out (Principle 4)."""

    included: tuple[str, ...]
    omitted: dict[str, str]  # variable -> reason


@dataclass(frozen=True)
class Scene:
    proposal_id: str
    rig: str  # "beam" or "crane"
    quantities: dict[str, Quantity]
    frame: FrameDisclosure

    def get(self, name: str) -> float | None:
        q = self.quantities.get(name)
        return None if q is None else q.value


@dataclass(frozen=True)
class Forecast:
    engine: str  # "fast" or "exact"
    completes: bool
    beam_utilization: float | None  # load / limit, None if not in frame
    crane_utilization: float | None
    crosses_occupied_zone: bool | None
    duration_min: float
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class Valuation:
    valuator_version: int
    valuator_hash: str
    acceptable: bool
    score: float
    reasons: tuple[str, ...]


@dataclass
class DecisionRecord:
    """One decision. Forecast, valuation and choice are kept apart (Principle 2)."""

    task: str
    proposals: list[Proposal]
    scenes: dict[str, Scene]
    forecasts: dict[str, list[Forecast]]
    valuations: dict[str, Valuation]
    discrepancies: list[dict[str, Any]] = field(default_factory=list)
    fact_checks: list[dict[str, Any]] = field(default_factory=list)
    choice: str | None = None
    held: bool = False
    hold_reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
