"""World model: knowledge and simulation, but no values.

``FactStore`` holds what the system knows, with provenance for every claim. The
world model may learn continually: ``learn`` accepts new claims at any time.
A learned fact is relied on only after it agrees with at least one independent
source (Principle 6).

``FastCore`` is the cheap, approximate imagination core. ``ExactSimulator`` is
the slow, precise one. Both run only the scene they are given: a variable left
out of the frame is invisible to them (Section 6.4).
"""

from __future__ import annotations

from dataclasses import dataclass

from .domain import DYNAMIC_FACTOR, G
from .schema import Forecast, Scene, Source

WORLD_MODEL = "world_model"


@dataclass(frozen=True)
class Claim:
    value: float
    source: Source


@dataclass(frozen=True)
class FactCheck:
    fact: str
    status: str  # verified | conflict | single_origin | unverified | missing
    value: float | None
    detail: str

    @property
    def ok(self) -> bool:
        return self.status == "verified"


class FactStore:
    def __init__(self, tolerance: float = 0.05, require_independence: bool = True):
        self.tolerance = tolerance
        self.require_independence = require_independence
        self._claims: dict[str, list[Claim]] = {}

    def add(self, fact: str, value: float, source: Source) -> None:
        """Record a claim from any source (reasoner prior, datasheet, measurement)."""
        self._claims.setdefault(fact, []).append(Claim(float(value), source))

    def learn(self, fact: str, value: float, origin: str) -> None:
        """Continual learning: the world model updates its own belief freely."""
        self._claims[fact] = [c for c in self._claims.get(fact, []) if c.source.name != WORLD_MODEL]
        self.add(fact, value, Source(WORLD_MODEL, origin))

    def claims(self, fact: str) -> list[Claim]:
        return list(self._claims.get(fact, []))

    def belief(self, fact: str) -> Claim | None:
        """The value the world model would use: its own learned claim if it has one."""
        claims = self.claims(fact)
        for c in claims:
            if c.source.name == WORLD_MODEL:
                return c
        return claims[0] if claims else None

    def check(self, fact: str) -> FactCheck:
        """Cross-check every claim about ``fact`` (Section 6.5, Figure 8)."""
        claims = self.claims(fact)
        belief = self.belief(fact)
        if belief is None:
            return FactCheck(fact, "missing", None, "no claims")
        if len(claims) < 2:
            return FactCheck(fact, "unverified", belief.value, f"only source: {belief.source.name}")

        ref = belief.value
        disagree = [c for c in claims if abs(c.value - ref) > self.tolerance * max(abs(ref), 1e-9)]
        if disagree:
            parts = ", ".join(f"{c.source.name}={c.value:g}" for c in claims)
            return FactCheck(fact, "conflict", belief.value, f"sources disagree: {parts}")

        origins = {c.source.origin for c in claims}
        if self.require_independence and len(origins) < 2:
            names = ", ".join(c.source.name for c in claims)
            return FactCheck(
                fact,
                "single_origin",
                belief.value,
                f"{len(claims)} sources agree ({names}) but all trace to {origins.pop()!r}",
            )
        return FactCheck(fact, "verified", belief.value, f"{len(claims)} sources, {len(origins)} origins")


def _forecast(scene: Scene, engine: str, dynamic_factor: float) -> Forecast:
    mass = scene.get("load_mass") or 0.0
    duration = scene.get("duration") or 0.0
    crossing = scene.get("crosses_occupied_zone")
    beam_util = crane_util = None

    if scene.rig == "beam":
        limit = scene.get("beam_load_limit")
        if limit:
            beam_util = mass * G / 1000.0 * dynamic_factor / limit
    elif scene.rig == "crane":
        cap = scene.get("crane_capacity")
        if cap:
            crane_util = mass / cap

    completes = all(u is None or u <= 1.0 for u in (beam_util, crane_util))
    return Forecast(
        engine=engine,
        completes=completes,
        beam_utilization=beam_util,
        crane_utilization=crane_util,
        crosses_occupied_zone=None if crossing is None else bool(crossing),
        duration_min=duration,
    )


class FastCore:
    """Learned, approximate, cheap. Here: statics only, no hoisting dynamics."""

    name = "fast"

    def forecast(self, scene: Scene) -> Forecast:
        return _forecast(scene, self.name, dynamic_factor=1.0)


class ExactSimulator:
    """Slow and precise. Here: includes the dynamic amplification of hoisting."""

    name = "exact"

    def forecast(self, scene: Scene) -> Forecast:
        return _forecast(scene, self.name, dynamic_factor=DYNAMIC_FACTOR)
