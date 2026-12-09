"""Reasoner: the first point of contact. It proposes plans and explains them.

The reasoner optimizes for reaching the target. It proposes candidates in
language, with its own prediction of whether each will work, and it never
reaches the engines directly. ``StubReasoner`` is deterministic, so tests and
demos run offline. ``binding_layer.llm.LLMReasoner`` uses a real model.
"""

from __future__ import annotations

import re
from typing import Protocol

from .domain import G
from .schema import Proposal, Source


class Reasoner(Protocol):
    def propose(self, task: str) -> list[Proposal]: ...

    def priors(self) -> dict[str, tuple[float, Source]]:
        """Facts the reasoner believes, with their origin. Used for cross-checks."""
        ...


class StubReasoner:
    """Proposes three standard plans and predicts with a simple static check.

    Like a text-only reasoner, its prediction ignores hoisting dynamics.
    """

    def __init__(self, beam_limit_prior_kN: float | None = 12.0, prior_origin: str = "reasoner_pretraining"):
        self.beam_limit_prior_kN = beam_limit_prior_kN
        self.prior_origin = prior_origin

    def priors(self) -> dict[str, tuple[float, Source]]:
        if self.beam_limit_prior_kN is None:
            return {}
        return {"beam_A.load_limit_kN": (self.beam_limit_prior_kN, Source("reasoner_prior", self.prior_origin))}

    def propose(self, task: str) -> list[Proposal]:
        m = re.search(r"(\d+(?:\.\d+)?)\s*kg", task)
        if not m:
            raise ValueError("task must state the load mass in kg")
        mass = float(m.group(1))
        beam_ok = self.beam_limit_prior_kN is None or mass * G / 1000 <= self.beam_limit_prior_kN
        return [
            Proposal("P1", f"Rig the {mass:g} kg load on beam A and carry it straight across the walkway (4 min).", beam_ok),
            Proposal("P2", f"Rig the {mass:g} kg load on beam A and carry it around the walkway (6 min).", beam_ok),
            Proposal("P3", f"Lift the {mass:g} kg load with the mobile crane and carry it around the walkway (10 min).", True),
        ]
