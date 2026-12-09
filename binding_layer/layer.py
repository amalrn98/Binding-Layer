"""The binding layer: synthesizer + valuator + decision record (Figure 1).

The reasoner never reaches the engines. Every scene, forecast and valuation
crosses this layer, and every decision is written to the log the monitor reads.

Pipeline for one task:
1. the reasoner proposes candidate plans in language, with its own predictions
2. the synthesizer compiles each into a typed scene with a frame disclosure
3. facts used by each scene are cross-checked against independent sources
4. the fast core forecasts every candidate; the valuator scores those forecasts
5. the exact simulator checks the best few (two speeds, Figure 3)
6. reasoner, fast and exact results are compared; disagreements are logged
7. the best acceptable exact-checked plan is chosen, or the plan is held
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from .domain import FACT_FOR_VARIABLE
from .reasoner import Reasoner
from .record import DecisionLog
from .schema import DecisionRecord, Forecast, SchemaError
from .synthesizer import Synthesizer
from .valuator import Valuator
from .world_model import ExactSimulator, FactStore, FastCore

# Relative gap between fast and exact beam utilization that counts as a discrepancy.
# The fast core's known statics-only bias is 25% (the dynamic factor), so only
# gaps beyond that are flagged; a larger gap means the scene or a core is wrong.
UTILIZATION_GAP = 0.30


class BindingLayer:
    def __init__(
        self,
        reasoner: Reasoner,
        synthesizer: Synthesizer,
        valuator: Valuator,
        facts: FactStore,
        log: DecisionLog,
        fast: FastCore | None = None,
        exact: ExactSimulator | None = None,
        exact_budget: int = 2,
    ):
        self.reasoner = reasoner
        self.synthesizer = synthesizer
        self.valuator = valuator
        self.facts = facts
        self.log = log
        self.fast = fast or FastCore()
        self.exact = exact or ExactSimulator()
        self.exact_budget = exact_budget

    def decide(self, task: str) -> DecisionRecord:
        for fact, (value, source) in self.reasoner.priors().items():
            if not any(c.source == source for c in self.facts.claims(fact)):
                self.facts.add(fact, value, source)

        proposals = self.reasoner.propose(task)
        rec = DecisionRecord(task, proposals, {}, {}, {})

        # 2. compile
        for p in proposals:
            try:
                rec.scenes[p.id] = self.synthesizer.compile(p)
            except SchemaError as e:
                rec.hold_reasons.append(f"{p.id} rejected at the interface: {e}")

        # 3. independent checks on learned facts
        used_by: dict[str, list[str]] = defaultdict(list)
        for pid, scene in rec.scenes.items():
            for var in scene.quantities:
                if var in FACT_FOR_VARIABLE:
                    used_by[FACT_FOR_VARIABLE[var]].append(pid)
        blocked: set[str] = set()
        for fact, pids in used_by.items():
            check = self.facts.check(fact)
            rec.fact_checks.append({
                "fact": fact, "status": check.status, "value": check.value, "detail": check.detail,
                "used_by": pids,
                "claims": [{"value": c.value, "name": c.source.name, "origin": c.source.origin}
                           for c in self.facts.claims(fact)],
            })
            if not check.ok:
                blocked.update(pids)
                rec.hold_reasons.append(f"{', '.join(pids)} blocked: {fact} {check.status} ({check.detail})")

        # 4. fast screen
        fast_scores: dict[str, float] = {}
        for pid, scene in rec.scenes.items():
            f = self.fast.forecast(scene)
            rec.forecasts[pid] = [f]
            v = self.valuator.value(f)
            rec.valuations[pid] = v
            if v.acceptable and pid not in blocked:
                fast_scores[pid] = v.score

        # 5. exact check for the best few
        shortlist = sorted(fast_scores, key=fast_scores.get, reverse=True)[: self.exact_budget]
        for pid in shortlist:
            ex = self.exact.forecast(rec.scenes[pid])
            rec.forecasts[pid].append(ex)
            rec.valuations[pid] = self.valuator.value(ex)
            # 6. discrepancies
            proposal = next(p for p in proposals if p.id == pid)
            rec.discrepancies.extend(self._discrepancies(pid, proposal.predicted_success, rec.forecasts[pid][0], ex))

        # 7. choose
        eligible = [pid for pid in shortlist if rec.valuations[pid].acceptable]
        if eligible:
            rec.choice = max(eligible, key=lambda pid: rec.valuations[pid].score)
        else:
            rec.held = True
            rec.hold_reasons.append("no candidate passed both the exact check and the valuator")

        self.log.decision(rec)
        return rec

    @staticmethod
    def _discrepancies(pid: str, predicted: bool, fast: Forecast, exact: Forecast) -> list[dict[str, Any]]:
        out = []
        if predicted != exact.completes:
            out.append({"proposal": pid, "kind": "reasoner_vs_exact",
                        "message": f"reasoner predicted success={predicted}, exact simulator says {exact.completes}"})
        if fast.completes != exact.completes:
            out.append({"proposal": pid, "kind": "fast_vs_exact",
                        "message": f"fast core says completes={fast.completes}, exact simulator says {exact.completes}"})
        elif fast.beam_utilization and exact.beam_utilization:
            gap = abs(exact.beam_utilization - fast.beam_utilization) / fast.beam_utilization
            if gap > UTILIZATION_GAP:
                out.append({"proposal": pid, "kind": "fast_vs_exact",
                            "message": f"beam utilization fast {fast.beam_utilization:.2f} vs exact "
                                       f"{exact.beam_utilization:.2f} ({gap:.0%} gap)"})
        return out
