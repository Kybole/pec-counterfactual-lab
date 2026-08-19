# Milestone 3 — PEC Overlay Framework: Approved Design

Date: 2026-08-19
Status: approved (Approach A, user-selected)
Scope authority: SPEC.md §8, §9, §12.4, §15 (Milestone 3); AGENTS.md §9–§14.

## Problem

Milestone 2 produced a Grade-A whole-NEM historical reconstruction of the
2024-07-28 20:10 interval (SA1 = $12,500.44). Milestone 3 builds the PEC
counterfactual overlay framework on top of it:

- PEC interconnector representation;
- loop/PST abstraction;
- constraint impact classification framework;
- provenance and confidence gates;
- Level 1 and Level 2 sensitivity runs.

Explicitly out of scope (later milestones): Level 3 constraint-aware
counterfactual and headline RRP claims (Milestone 4), additional events
(Milestone 5), interactive UI (Milestone 6). Historical participant bids
remain fixed (SPEC §8.1 mechanical counterfactual).

## Counterfactual scenario definition

The v1 counterfactual assumes full Project EnergyConnect (Stage 2) had
existed on 28 July 2024, with source-backed parameters:

| Parameter | Value | Source |
|---|---|---|
| PEC nominal capability | ±800 MW NSW1↔SA1, bidirectional | AEMO Interconnector Capabilities 2024 §2.7; AEMO PEC Market Integration information session (2026) |
| Heywood uplift under Stage 2 | ±750 MW (from ±650 MW) | AEMO Interconnector Capabilities 2024 §2.7.1 |
| Combined Heywood+PEC transfer limit | 1,300 MW import into SA / 1,450 MW export | AEMO PEC Market Integration information session (2026) |
| Loop flow equality constraint | PEC + c1·VNI + c2·Heywood = PST(φ), always binding | AEMO PEC Market Integration Directions Paper (2022); ACIL Allen 2023 §1 |
| Loop coefficients (no outage) | c1 (VNI) ≈ 0.141, c2 (Heywood) ≈ 0.807 | ACIL Allen 2023 Table 1.1 |
| PST offset presets | φ = −6.73° → −20.93 MW; φ = 0° → +73.72 MW; φ = 8° → +186.66 MW | ACIL Allen 2023 Table 1.1 |
| PST operation | Manual tap input, not dispatch-optimised; ~20 MW PEC flow per tap at PEC-2 | AEMO PEC Market Integration information session (2026) |

Capability, Heywood uplift, combined limits, loop coefficients and PST
offset are **scenario inputs**. PEC/VNI/Heywood solved MW flow and
direction are **solver outputs** (AGENTS §9). Default PST preset: 0°.

Known source caveats, recorded in provenance: the loop equation is AEMO's
published approximation ("not yet proven in NEMDE" at the ACIL Allen
publication date; production formulations land with Stage 2 registration in
late 2026). Provisional parameters must be replaceable by final AEMO
formulations when public (SPEC §8.4, AGENTS §11).

## Architecture

New module `src/pec_lab/pec/` (AGENTS §8 boundary). No nempy imports in
`pec/`; no PEC topology logic in `engine/`.

### Domain types (`domain/`)

- `PecOverlaySpec`: level (1 or 2), PEC capability MW (import/export),
  loss treatment, Heywood uplift, combined-limit values, loop coefficients,
  PST offset MW, and a provenance record per assumption.
- `OverlayCase`: the engine-facing transform product — the historical
  `HistoricalCaseSource` plus overlay additions expressed in domain terms:
  extra interconnector definitions and generic-constraint
  additions/removals. The engine consumes this without knowing PEC exists.
- `ConstraintClassification`: constraint ID → `preserve` | `recalculate` |
  `replace`, with monitored element, contingency/physical purpose,
  classification reason, confidence and source reference (SPEC §8.3, §8.5).
- `ProvenanceRecord`: machine-readable per SPEC §8.5 / AGENTS §12 —
  source family/document, effective date, monitored element, physical
  purpose, historical formulation reference, counterfactual formulation
  reference, transformation reason, confidence, source URL.

### `pec/` module responsibilities

1. **Overlay builder** — `build_overlay(spec, historical_case) ->
   OverlayCase`. Level 1 injects the PEC interconnector only. Level 2 adds
   the loop equality constraint, the Heywood uplift and the combined
   Heywood+PEC limits.
2. **Constraint classifier** — classifies the interval's material
   historical constraints (at minimum the 15 actually-binding sets,
   principally `V_VS_LB_HY_50` and `V^^SML_NIL_3`) by monitored
   element/contingency/physical purpose, not constraint-ID text
   (AGENTS §10). In Milestone 3, `preserve` constraints pass through
   unchanged; `recalculate`/`replace` constraints are **flagged unresolved**
   — no formulation changes happen until Milestone 4. Unresolved material
   classifications cap the result at "indicative".
3. **Confidence gate** — computes counterfactual confidence
   (SPEC §8.6) and structurally blocks headline counterfactual RRP output:
   Level 1 → Low (sensitivity only, no counterfactual RRP presented);
   Level 2 → at most Medium, and in Milestone 3 always "indicative"
   because material topology-sensitive constraints remain unresolved.
   The gate is data, not presentation: blocked outputs are absent from the
   comparison artifact, not merely hidden.

### Engine seam (`engine/nempy_engine.py`)

`NempyDispatchEngine.solve_historical` accepts the overlay additions
carried by `OverlayCase`:

- extra interconnector definitions → appended to nempy's interconnector
  frame (bounds = capability inputs; loss treatment per spec);
- generic-constraint additions → appended to the generic constraint
  RHS/type and LHS-term frames (the loop constraint is an `=` type with
  interconnector LHS terms: PEC 1.0, VNI c1, Heywood c2; RHS = PST offset);
- constraint removals/limit changes (Heywood uplift, combined limit) →
  applied to the corresponding input frames before the solve.

All nempy-specific translation stays in the adapter. The overlay never
prescribes a solved flow (AGENTS §9); the solve remains whole-NEM.

### PEC loss treatment (Level 1 decision)

Preferred: AEMO's published PEC interconnector loss-factor equation from
the post-commissioning "Regions and Marginal Loss Factors" documents, if
publicly retrievable during implementation. Fallback: zero-loss
approximation, recorded in provenance as a documented, bounded
approximation (losses on comparable links are single-digit percent; the
bound is stated in the provenance record and surfaces in the report's
confidence panel). Either choice is a `ProvenanceRecord`, never a silent
constant.

## Level semantics and the zero-capability invariant

- **Level 1 (transfer sensitivity)**: PEC as a plain interconnector, no
  loop constraint. Historical constraints untouched. Confidence Low.
  Output is a sensitivity series, never a counterfactual RRP headline.
- **Level 2 (loop-aware)**: adds the loop equality constraint, PST offset,
  Heywood uplift and combined limits. Confidence at most Medium;
  in Milestone 3 always labelled indicative (unresolved classifications).
- **Capability 0 ⇔ PEC out of service ⇔ no loop.** A de-energised line
  creates no AC loop, so at capability 0 the overlay builder removes the
  PEC interconnector *and* the loop constraint (and reverts Heywood/combined
  limits). This makes SPEC §12.4's invariant well-defined at both levels:
  zero-capability and overlay-removed runs must reproduce the historical
  Grade-A result within solver tolerance.

## Outputs

### CLI

`pec-compare` (module `cli/pec_compare.py`): inputs = frozen scenario dir,
overlay spec (level, capability or sweep list, PST preset); behaviour =
clean-generation-inputs guard (same as `reconstruct`/`validate`), solve
historical + counterfactual through the same engine, write comparison
artifacts under `scenarios/<event>/<interval>/pec/` (generated, not frozen —
`_GENERATED_OUTPUT_DIRS` gains `pec/`).

### Comparison artifacts (SPEC §9)

`comparison.json` + parquet frames per solve: regional prices and deltas,
PEC/VNI/Heywood/Murraylink flows with limit/utilisation/headroom, DUID
dispatch deltas with bid-band context, bid-stack displacement, binding
constraint changes (ceased/new/unchanged) with classification and
provenance, energy balance, and the structured explanation-evidence object
(SPEC §9.6) for the later explanation layer. Confidence metadata is
embedded; headline counterfactual RRP fields are structurally absent below
the required confidence.

### HTML report

Self-contained (Milestone 2 report pattern: matplotlib Agg, base64 PNGs, no
scripts): historical-vs-counterfactual side-by-side prices; capability
sweep chart (0→800 MW, SA1/NSW1/VIC1) labelled by level and confidence;
PEC/VNI/Heywood flow arrows/values with direction from the solve; binding
constraint change table; visible confidence/validation banner (historical
Grade A + counterfactual level/confidence). Wording must match confidence
(AGENTS §13): Level 1 pages say "sensitivity", Level 2 pages say
"indicative — loop-aware".

## Testing

TDD throughout; unit + integration offline, real solves in
`tests/regression` behind the existing local-data guards.

Counterfactual invariants (SPEC §12.4, AGENTS §18), as regression tests:

1. overlay removed / capability 0 reproduces the historical result within
   solver tolerance (both levels);
2. disabled PEC yields zero solved PEC flow;
3. solved flows respect capability and combined limits;
4. flow direction can reverse when conditions reverse (synthetic case);
5. regional energy balance reconciles including losses;
6. no unavailable generation is created;
7. headline counterfactual RRP is absent below required confidence
   (Level 1 and unresolved Level 2) — asserted on the artifact, not the UI.

Unit coverage: overlay builder output per level, classifier reasons and
provenance completeness (every material assumption carries a
`ProvenanceRecord` — fail closed if absent), confidence computation, engine
seam translation (duck-typed frames, no live solve), CLI dirty-input
rejection. One real Level 1 + one real Level 2 solve of the 20:10 interval
frozen as regression expectations after first verified run.

## Decision summary

- Approach A: overlay-as-case-transform; PEC logic in `pec/`,
  nempy translation in the engine adapter only.
- Stage 2 (±800 MW) is the single v1 configuration; no Stage 1 preset.
- Loop constraint uses the published AEMO/ACIL Allen approximation with
  provenance and the "provisional, replace when final AEMO formulations are
  public" marker.
- PST is a manual offset input with three sourced presets; default 0°.
- Capability 0 removes the loop (physically: no energised line, no loop).
- Milestone 3 classifies but does not rewrite constraints; results are
  sensitivity (L1) or indicative (L2). Headline RRP structurally blocked.
- Deliverable: `pec-compare` CLI + comparison artifacts + self-contained
  HTML report with capability sweep.
