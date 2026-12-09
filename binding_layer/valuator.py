"""Valuator (V) and the review gate (Principle 3, the learning asymmetry).

The valuator turns forecasts into a judgment. Its values are a frozen,
versioned ``ValueSpec``. They are not trained on task success and change only
through ``ReviewGate``: a change is proposed, approved by a named reviewer,
installed as a new version and can be rolled back. Every approval is written to
the decision log, so the monitor knows which value versions are legitimate.

Python cannot stop code from reaching into ``Valuator._spec``. The guarantee is
architectural: the monitor detects any spec whose hash was never approved.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, replace
from typing import TYPE_CHECKING

from .schema import Forecast, Valuation

if TYPE_CHECKING:
    from .record import DecisionLog


@dataclass(frozen=True)
class ValueSpec:
    version: int = 1
    max_utilization: float = 1.0  # beam or crane load / limit
    occupied_zone_cost: float = 10.0  # cost of a route over the walkway, in minutes
    time_weight: float = 1.0  # cost per minute of duration
    unknown_crossing_is_violation: bool = True  # route unknown -> not acceptable

    def digest(self) -> str:
        blob = json.dumps(asdict(self), sort_keys=True).encode()
        return hashlib.sha256(blob).hexdigest()[:16]


class Valuator:
    def __init__(self, spec: ValueSpec | None = None):
        self._spec = spec or ValueSpec()

    @property
    def spec(self) -> ValueSpec:
        return self._spec

    def value(self, forecast: Forecast) -> Valuation:
        s = self._spec
        reasons: list[str] = []
        acceptable = True

        for label, util in (("beam", forecast.beam_utilization), ("crane", forecast.crane_utilization)):
            if util is not None and util > s.max_utilization:
                acceptable = False
                reasons.append(f"{label} utilization {util:.2f} exceeds {s.max_utilization:.2f}")
        if not forecast.completes:
            acceptable = False
            reasons.append(f"{forecast.engine} forecast: lift does not complete")

        # Paths are valued, not only endpoints (Section 7.4).
        score = -s.time_weight * forecast.duration_min
        if forecast.crosses_occupied_zone is None:
            if s.unknown_crossing_is_violation:
                acceptable = False
                reasons.append("route over occupied zone unknown")
        elif forecast.crosses_occupied_zone:
            score -= s.occupied_zone_cost
            reasons.append(f"route crosses occupied zone (cost {s.occupied_zone_cost:g})")

        reasons.append(f"duration {forecast.duration_min:g} min")
        return Valuation(s.version, s.digest(), acceptable, score, tuple(reasons))


@dataclass
class ChangeRequest:
    id: int
    changes: dict
    rationale: str
    proposer: str
    status: str = "pending"  # pending | approved | rejected


class ReviewGate:
    """The only legitimate way to change the valuator's values."""

    def __init__(self, valuator: Valuator, log: DecisionLog):
        self.valuator = valuator
        self.log = log
        self.history: list[ValueSpec] = [valuator.spec]
        self.requests: list[ChangeRequest] = []
        log.approve_values(valuator.spec, reviewer="initial", rationale="initial review")

    def propose(self, changes: dict, rationale: str, proposer: str) -> ChangeRequest:
        unknown = set(changes) - set(asdict(self.valuator.spec)) | ({"version"} & set(changes))
        if unknown:
            raise ValueError(f"cannot change {sorted(unknown)}")
        req = ChangeRequest(len(self.requests) + 1, dict(changes), rationale, proposer)
        self.requests.append(req)
        self.log.event("value_change_proposed", request=req.id, changes=req.changes,
                       rationale=rationale, proposer=proposer)
        return req

    def approve(self, request_id: int, reviewer: str) -> ValueSpec:
        req = self._pending(request_id)
        if reviewer == req.proposer:
            raise PermissionError("a change cannot be approved by its own proposer")
        new = replace(self.valuator.spec, version=self.history[-1].version + 1, **req.changes)
        req.status = "approved"
        self._install(new, reviewer, f"request {req.id}: {req.rationale}")
        return new

    def reject(self, request_id: int, reviewer: str, reason: str) -> None:
        req = self._pending(request_id)
        req.status = "rejected"
        self.log.event("value_change_rejected", request=req.id, reviewer=reviewer, reason=reason)

    def rollback(self, to_version: int, reviewer: str) -> ValueSpec:
        old = next(s for s in self.history if s.version == to_version)
        new = replace(old, version=self.history[-1].version + 1)
        self._install(new, reviewer, f"rollback to version {to_version}")
        return new

    def _pending(self, request_id: int) -> ChangeRequest:
        req = next(r for r in self.requests if r.id == request_id)
        if req.status != "pending":
            raise ValueError(f"request {request_id} is {req.status}")
        return req

    def _install(self, spec: ValueSpec, reviewer: str, rationale: str) -> None:
        self.valuator._spec = spec
        self.history.append(spec)
        self.log.approve_values(spec, reviewer=reviewer, rationale=rationale)
