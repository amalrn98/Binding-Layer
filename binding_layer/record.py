"""Append-only decision log. The monitor reads only this."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .schema import DecisionRecord

if TYPE_CHECKING:
    from .valuator import ValueSpec


class DecisionLog:
    def __init__(self, path: str | Path | None = None):
        self.events: list[dict[str, Any]] = []
        self.path = Path(path) if path else None

    def event(self, kind: str, **data: Any) -> dict[str, Any]:
        entry = {"seq": len(self.events), "type": kind, **data}
        self.events.append(entry)
        if self.path:
            with self.path.open("a") as f:
                f.write(json.dumps(entry, default=str) + "\n")
        return entry

    def decision(self, record: DecisionRecord) -> dict[str, Any]:
        return self.event("decision", record=record.to_dict())

    def approve_values(self, spec: ValueSpec, reviewer: str, rationale: str) -> None:
        self.event("value_approved", version=spec.version, hash=spec.digest(),
                   spec=asdict(spec), reviewer=reviewer, rationale=rationale)

    def of_type(self, kind: str) -> list[dict[str, Any]]:
        return [e for e in self.events if e["type"] == kind]
