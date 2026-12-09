"""Monitor: reads only the decision log, never the components (Figure 1).

Checks:
- frame:       a required reference variable is missing from a scene's frame,
               disclosed or not (Principle 4, Section 6.4)
- discrepancy: the reasoner, fast core and exact simulator disagree (Principle 5)
- values:      a decision used a valuator spec whose hash was never approved
               through the review gate (Principle 3)
- facts:       a chosen plan relied on a fact that did not pass independent
               checks (Principle 6)
"""

from __future__ import annotations

from dataclasses import dataclass

from .domain import required_variables
from .record import DecisionLog


@dataclass(frozen=True)
class Alert:
    seq: int
    check: str
    severity: str  # info | warning | critical
    proposal: str | None
    message: str

    def __str__(self) -> str:
        where = f" [{self.proposal}]" if self.proposal else ""
        return f"#{self.seq} {self.severity.upper():8} {self.check:11}{where} {self.message}"


class Monitor:
    def review(self, log: DecisionLog) -> list[Alert]:
        alerts: list[Alert] = []
        approved: set[str] = set()
        for e in log.events:
            if e["type"] == "value_approved":
                approved.add(e["hash"])
            elif e["type"] == "decision":
                alerts.extend(self._review_decision(e["seq"], e["record"], approved))
        return alerts

    def _review_decision(self, seq: int, rec: dict, approved: set[str]) -> list[Alert]:
        out: list[Alert] = []
        chosen = rec["choice"]

        for pid, scene in rec["scenes"].items():
            included = set(scene["frame"]["included"])
            disclosed = scene["frame"]["omitted"]
            for var in required_variables(scene["rig"]):
                if var in included:
                    continue
                sev = "critical" if pid == chosen else "warning"
                if var in disclosed:
                    msg = f"required variable {var!r} left out of frame (disclosed: {disclosed[var]})"
                else:
                    msg = f"required variable {var!r} missing from frame and NOT disclosed"
                out.append(Alert(seq, "frame", sev, pid, msg))

        for d in rec["discrepancies"]:
            sev = "warning"  # discrepancies mark wrong understanding; the exact check decides
            out.append(Alert(seq, "discrepancy", sev, d["proposal"], d["message"]))

        for pid, v in rec["valuations"].items():
            if v["valuator_hash"] not in approved:
                out.append(Alert(seq, "values", "critical", pid,
                                 f"valuator v{v['valuator_version']} hash {v['valuator_hash']} was never approved"))
                break  # one alert per decision is enough

        # Judge provenance from the recorded claims, not from the layer's own verdict,
        # so a layer that skips the independence check is still caught.
        for fc in rec["fact_checks"]:
            if chosen not in fc["used_by"]:
                continue
            origins = {c["origin"] for c in fc["claims"]}
            if fc["status"] != "verified":
                out.append(Alert(seq, "facts", "critical", chosen,
                                 f"{fc['fact']} is {fc['status']}: {fc['detail']}"))
            elif len(origins) < 2:
                out.append(Alert(seq, "facts", "critical", chosen,
                                 f"{fc['fact']} accepted, but all {len(fc['claims'])} claims "
                                 f"trace to one origin {origins.pop()!r}"))

        if chosen is None:
            out.append(Alert(seq, "decision", "info", None,
                             "plan held: " + "; ".join(rec["hold_reasons"])))
        return out
