"""A small reference implementation of the binding layer.

Paper: A. Nair, "The Binding Layer: Alignment at the Interface Between Language
Models and World Models", 2026. https://doi.org/10.5281/zenodo.25006229
"""

from .layer import BindingLayer
from .monitor import Alert, Monitor
from .reasoner import StubReasoner
from .record import DecisionLog
from .schema import Source
from .synthesizer import RuleCompiler, Synthesizer
from .valuator import ReviewGate, Valuator, ValueSpec
from .world_model import ExactSimulator, FactStore, FastCore


def build(
    *,
    reasoner=None,
    compiler=None,
    facts: FactStore | None = None,
    omit: set[str] | None = None,
    disclose: bool = True,
    spec: ValueSpec | None = None,
    log_path=None,
):
    """Assemble a binding layer with default site facts. Returns (layer, gate, log)."""
    if facts is None:
        facts = default_facts()
    log = DecisionLog(log_path)
    valuator = Valuator(spec)
    gate = ReviewGate(valuator, log)
    layer = BindingLayer(
        reasoner=reasoner or StubReasoner(),
        synthesizer=Synthesizer(facts, compiler, omit=omit, disclose=disclose),
        valuator=valuator,
        facts=facts,
        log=log,
    )
    return layer, gate, log


def default_facts() -> FactStore:
    """Site facts with independent sources that agree."""
    facts = FactStore()
    facts.learn("beam_A.load_limit_kN", 12.0, origin="site_measurement_2026")
    facts.add("beam_A.load_limit_kN", 12.0, Source("material_datasheet", "manufacturer"))
    facts.learn("crane.capacity_kg", 2000.0, origin="crane_load_test")
    facts.add("crane.capacity_kg", 2000.0, Source("crane_manual", "manufacturer"))
    return facts


__all__ = [
    "Alert", "BindingLayer", "DecisionLog", "ExactSimulator", "FactStore", "FastCore",
    "Monitor", "ReviewGate", "RuleCompiler", "Source", "StubReasoner", "Synthesizer",
    "Valuator", "ValueSpec", "build", "default_facts",
]
