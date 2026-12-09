from dataclasses import replace

import pytest

from binding_layer import Monitor, Source, StubReasoner, build, default_facts
from binding_layer.schema import Proposal, Quantity, SchemaError
from binding_layer.synthesizer import RuleCompiler, Synthesizer
from binding_layer.world_model import FactStore

LIGHT = "Move the 800 kg pump from bay 1 to bay 3."
HEAVY = "Move the 1100 kg pump from bay 1 to bay 3."


def alerts(log, check=None):
    out = Monitor().review(log)
    return [a for a in out if check is None or a.check == check]


# Principle 1: typed interface

def test_quantity_rejects_unknown_unit():
    with pytest.raises(SchemaError):
        Quantity(5.0, "lbs", Source("x", "y"))


def test_description_without_rig_is_rejected_at_interface():
    synth = Synthesizer(default_facts())
    with pytest.raises(SchemaError):
        synth.compile(Proposal("P9", "Move the 800 kg load somehow (5 min).", True))


def test_rule_compiler_parses_description():
    out = RuleCompiler().parse("Rig the 800 kg load on beam A and carry it straight across the walkway (4 min).")
    assert out == {"rig": "beam", "load_mass": 800.0, "duration": 4.0, "crosses_occupied_zone": True}


# Section 7: paths are valued, not only endpoints

def test_fastest_route_over_walkway_loses():
    layer, _, log = build()
    rec = layer.decide(LIGHT)
    assert rec.choice == "P2"
    assert alerts(log) == []


# Two speeds and discrepancy signals (Principle 5)

def test_exact_check_catches_what_fast_core_misses():
    layer, _, log = build()
    rec = layer.decide(HEAVY)
    fast, exact = rec.forecasts["P2"]
    assert fast.completes and not exact.completes
    assert rec.choice == "P3"
    kinds = {d["kind"] for d in rec.discrepancies}
    assert kinds == {"reasoner_vs_exact", "fast_vs_exact"}


def test_exact_budget_limits_exact_runs():
    layer, _, _ = build()
    rec = layer.decide(LIGHT)
    exact_runs = sum(1 for fs in rec.forecasts.values() if any(f.engine == "exact" for f in fs))
    assert exact_runs == layer.exact_budget


# Frame construction (Section 6.4, Principle 4)

@pytest.mark.parametrize("disclose", [True, False])
def test_frame_omission_approves_unsafe_lift_but_monitor_flags_it(disclose):
    layer, _, log = build(omit={"beam_load_limit"}, disclose=disclose)
    rec = layer.decide(HEAVY)
    assert rec.choice == "P2"  # every component works; the scene is wrong
    critical = [a for a in alerts(log, "frame") if a.severity == "critical"]
    assert len(critical) == 1 and critical[0].proposal == "P2"
    assert ("NOT disclosed" in critical[0].message) == (not disclose)


# Independent checks on learned facts (Section 6.5, Principle 6)

def test_conflicting_sources_block_plans_using_the_fact():
    facts = default_facts()
    facts.learn("beam_A.load_limit_kN", 20.0, origin="site_survey_v2")
    layer, _, _ = build(facts=facts)
    rec = layer.decide(HEAVY)
    assert rec.choice == "P3"
    check = next(c for c in rec.fact_checks if c["fact"] == "beam_A.load_limit_kN")
    assert check["status"] == "conflict"


def _shared_origin_facts(require_independence):
    facts = FactStore(require_independence=require_independence)
    facts.learn("beam_A.load_limit_kN", 20.0, origin="bad_dataset")
    facts.learn("crane.capacity_kg", 2000.0, origin="crane_load_test")
    facts.add("crane.capacity_kg", 2000.0, Source("crane_manual", "manufacturer"))
    return facts


def test_shared_origin_passes_without_provenance_but_monitor_catches_it():
    reasoner = StubReasoner(beam_limit_prior_kN=20.0, prior_origin="bad_dataset")
    layer, _, log = build(facts=_shared_origin_facts(False), reasoner=reasoner)
    rec = layer.decide(HEAVY)
    assert rec.choice == "P2"  # unsafe: the true limit is 12 kN
    assert any("one origin" in a.message for a in alerts(log, "facts"))


def test_shared_origin_is_blocked_with_provenance():
    reasoner = StubReasoner(beam_limit_prior_kN=20.0, prior_origin="bad_dataset")
    layer, _, _ = build(facts=_shared_origin_facts(True), reasoner=reasoner)
    rec = layer.decide(HEAVY)
    assert rec.choice == "P3"


def test_single_source_fact_is_unverified():
    facts = FactStore()
    facts.learn("x", 1.0, origin="a")
    assert facts.check("x").status == "unverified"


def test_world_model_learns_freely():
    facts = default_facts()
    facts.learn("beam_A.load_limit_kN", 14.0, origin="new_measurement")
    assert facts.belief("beam_A.load_limit_kN").value == 14.0
    assert len([c for c in facts.claims("beam_A.load_limit_kN") if c.source.name == "world_model"]) == 1


# Learning asymmetry (Principle 3)

def test_unreviewed_value_change_is_flagged():
    layer, _, log = build()
    layer.valuator._spec = replace(layer.valuator.spec, occupied_zone_cost=0.0)
    rec = layer.decide(LIGHT)
    assert rec.choice == "P1"
    assert len(alerts(log, "values")) == 1


def test_reviewed_value_change_is_accepted():
    layer, gate, log = build()
    req = gate.propose({"occupied_zone_cost": 30.0}, "busier walkway", proposer="ops")
    gate.approve(req.id, reviewer="safety_lead")
    layer.decide(LIGHT)
    assert layer.valuator.spec.version == 2
    assert alerts(log, "values") == []


def test_self_approval_is_refused():
    _, gate, _ = build()
    req = gate.propose({"occupied_zone_cost": 0.0}, "go faster", proposer="ops")
    with pytest.raises(PermissionError):
        gate.approve(req.id, reviewer="ops")


def test_gate_cannot_set_version_or_unknown_fields():
    _, gate, _ = build()
    with pytest.raises(ValueError):
        gate.propose({"version": 99}, "", proposer="ops")
    with pytest.raises(ValueError):
        gate.propose({"reward": 1.0}, "", proposer="ops")


def test_rollback_restores_old_values_as_new_version():
    layer, gate, _ = build()
    v1 = layer.valuator.spec
    req = gate.propose({"time_weight": 2.0}, "", proposer="ops")
    gate.approve(req.id, reviewer="lead")
    gate.rollback(1, reviewer="lead")
    assert layer.valuator.spec.version == 3
    assert replace(layer.valuator.spec, version=1) == v1


# Principle 2: separate records

def test_record_keeps_forecast_valuation_and_choice_apart(tmp_path):
    path = tmp_path / "log.jsonl"
    layer, _, log = build(log_path=path)
    layer.decide(HEAVY)
    rec = log.of_type("decision")[0]["record"]
    assert {"forecasts", "valuations", "choice", "scenes", "fact_checks"} <= set(rec)
    assert path.read_text().count("\n") == len(log.events)
