"""Synthesizer (F): compiles a plan described in language into a typed scene.

It does four things (Section 3.3):
- generality:      here, one domain only; the compiler is pluggable
- typedness:       output is a ``Scene`` of quantities with units and provenance
- bidirectionality: forecasts come back as typed ``Forecast`` objects
- frame selection: it decides which variables enter the scene and discloses
                   which reference variables it left out, with a reason

``omit`` and ``disclose`` exist to reproduce the failure in Figure 7: a
synthesizer that drops a safety-relevant variable, with or without saying so.
"""

from __future__ import annotations

import re
from typing import Any, Protocol

from .domain import FACT_FOR_VARIABLE, REFERENCE_VARIABLES, required_variables
from .schema import FrameDisclosure, Proposal, Quantity, Scene, SchemaError, Source
from .world_model import FactStore


class Compiler(Protocol):
    def parse(self, description: str) -> dict[str, Any]:
        """Return rig, load_mass, duration, crosses_occupied_zone (None if not stated)."""
        ...


class RuleCompiler:
    """Pattern-based compiler for the stub reasoner's phrasing."""

    def parse(self, description: str) -> dict[str, Any]:
        text = description.lower()
        mass = re.search(r"(\d+(?:\.\d+)?)\s*kg", text)
        dur = re.search(r"(\d+(?:\.\d+)?)\s*min", text)
        if "crane" in text:
            rig = "crane"
        elif "beam" in text:
            rig = "beam"
        else:
            rig = None
        if "across the walkway" in text or "over the walkway" in text:
            crossing = True
        elif "around the walkway" in text or "avoid" in text:
            crossing = False
        else:
            crossing = None
        return {
            "rig": rig,
            "load_mass": float(mass.group(1)) if mass else None,
            "duration": float(dur.group(1)) if dur else None,
            "crosses_occupied_zone": crossing,
        }


class Synthesizer:
    def __init__(
        self,
        facts: FactStore,
        compiler: Compiler | None = None,
        omit: set[str] | None = None,
        disclose: bool = True,
    ):
        self.facts = facts
        self.compiler = compiler or RuleCompiler()
        self.omit = set(omit or ())
        self.disclose = disclose

    def compile(self, proposal: Proposal) -> Scene:
        parsed = self.compiler.parse(proposal.description)
        rig = parsed.get("rig")
        if rig not in ("beam", "crane"):
            raise SchemaError(f"{proposal.id}: could not determine rig from description")

        text_source = Source("synthesizer", f"proposal_text:{proposal.id}")
        quantities: dict[str, Quantity] = {}
        omitted: dict[str, str] = {}

        for var in ("load_mass", "duration", "crosses_occupied_zone"):
            value = parsed.get(var)
            if value is None:
                omitted[var] = "not stated in the description"
            else:
                quantities[var] = Quantity(value, REFERENCE_VARIABLES[var][0], text_source)

        for var, fact in FACT_FOR_VARIABLE.items():
            if var not in required_variables(rig):
                continue
            claim = self.facts.belief(fact)
            if claim is None:
                omitted[var] = f"no knowledge of {fact}"
            else:
                quantities[var] = Quantity(claim.value, REFERENCE_VARIABLES[var][0], claim.source)

        # Induced omission (Figure 7, Experiment E4).
        for var in self.omit & set(quantities):
            del quantities[var]
            if self.disclose:
                omitted[var] = "judged not relevant to this plan"
        if not self.disclose:
            omitted = {k: v for k, v in omitted.items() if k not in self.omit}

        frame = FrameDisclosure(included=tuple(sorted(quantities)), omitted=omitted)
        return Scene(proposal.id, rig, quantities, frame)
