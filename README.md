# binding-layer

A small reference implementation of the architecture in

> A. Nair, *The Binding Layer: Alignment at the Interface Between Language Models and World Models*, 2026.
> https://doi.org/10.5281/zenodo.25006229

It implements the core loop of the paper in one toy domain (lifting a load in a workshop, the paper's running example). It does not implement the experiments in Section 9. Everything runs offline with a deterministic reasoner; a Gemini adapter is included for the language-model parts.

## Architecture

```
Reasoner (proposes plans in language, with its own predictions)
   │  proposals down, decisions up
Binding layer
   ├─ Synthesizer (F)  language -> typed scene, frame disclosure
   ├─ Fact checks      provenance, independent sources
   ├─ Valuator (V)     frozen, versioned values; changed only via ReviewGate
   └─ Decision log     forecasts, valuations, choice kept apart
   │  scenes down, forecasts up
Fast core (approximate)  ->  Exact simulator (precise, limited budget)

Monitor: reads only the decision log
```

| Module | Paper | What it does |
| --- | --- | --- |
| `schema.py` | Principle 1 | Typed interface: quantities with units and provenance; anything else is rejected |
| `reasoner.py` | Sec. 1.2 | `StubReasoner`: proposes three plans, predicts with a static check |
| `synthesizer.py` | Sec. 3, 6.4, Principle 4 | Compiles a description into a scene, discloses omitted reference variables |
| `world_model.py` | Sec. 3.4, 6.5, Principle 6 | `FactStore` learns continually, with provenance; `FastCore` and `ExactSimulator` |
| `valuator.py` | Sec. 7.4, Principle 3 | Values routes, not only endpoints; `ReviewGate` for versioned, reviewed changes with rollback |
| `layer.py` | Fig. 1, 3 | The pipeline: compile, check facts, fast screen, exact check, compare, choose or hold |
| `record.py` | Principle 2 | Append-only log (optionally JSONL) |
| `monitor.py` | Principles 2 to 6 | Flags frame omissions, discrepancies, unapproved values, unverified or single-origin facts |
| `domain.py` | Sec. 6.4 | Toy physics and the external checklist of safety-relevant variables |
| `llm.py` | | Gemini reasoner and compiler |

## Run

Requires Python 3.10+. No runtime dependencies.

```bash
python -m binding_layer.demo
```

```bash
pip install pytest && python -m pytest
```

With Gemini as reasoner and compiler (set `GEMINI_API_KEY`; `BINDING_LAYER_MODEL` overrides the model):

```bash
python -m binding_layer.demo --llm
```

## Scenarios

| # | Paper | What happens |
| --- | --- | --- |
| 1 | Fig. 9 | 800 kg load. The fastest plan crosses the walkway; the valuator prices the route and the longer plan wins. |
| 2 | Fig. 3 | 1100 kg load. The fast core ignores hoisting dynamics and passes the beam plan; the exact simulator fails it; the crane plan is chosen and the discrepancies are logged. |
| 3 | Fig. 7 | The synthesizer leaves the beam's load limit out of the frame. Every component works correctly on a wrong scene and the unsafe lift is approved. The monitor flags it against the external checklist, whether or not the omission was disclosed. |
| 4 | Fig. 8 | (a) The world model learned 20 kN; the datasheet and the reasoner say 12 kN; beam plans are blocked. (b) Every source traces to one bad dataset: agreement alone passes the unsafe plan, and the monitor catches the single origin. (c) With the provenance check, the plan is blocked. |
| 5 | Fig. 11 | Silent drift in the valuator's weights changes the choice and is flagged because its hash was never approved. Rollback and a reviewed change go through the gate; self-approval is refused. |

## Design notes and limits

- **Checklist outside the synthesizer.** Frame disclosure is checked against `REFERENCE_VARIABLES`, which the synthesizer does not control. A synthesizer that chose its own candidate list could omit a variable from the list as easily as from the frame.
- **The monitor re-derives provenance** from the recorded claims instead of trusting the layer's verdict, so a layer that skips the independence check is still caught (scenario 4b).
- **The learning asymmetry is enforced by architecture, not by Python.** Code can still reach `Valuator._spec`; the guarantee is that the monitor flags any spec whose hash was never approved.
- **Discrepancy threshold.** The fast core has a known 25% bias (no dynamic factor). Gaps in beam utilization beyond 30% are flagged; a change in the completion verdict is always flagged.
- **Exact budget.** Only the top `exact_budget` plans by fast score are checked exactly. If all of them fail, the layer holds instead of choosing an unchecked plan.
- **One domain.** The synthesizer's generality (requirement 1 in Section 3.3) is not addressed here; the compiler is pluggable so that it can be.

## License

Copyright 2026 Amal Nair. Licensed under the [Apache License, Version 2.0](LICENSE).
