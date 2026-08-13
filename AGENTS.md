# AGENTS.md — PEC Counterfactual Lab

This file defines mandatory working rules for Codex and other coding agents operating in this repository.

## 1. Read before changing code

Before implementation or modification:

1. Read `SPEC.md` in full.
2. Read the current approved design in `docs/superpowers/specs/`.
3. Read the implementation plan for the task, when present.
4. Inspect the relevant existing modules and tests before editing.
5. Use the applicable Superpowers workflow. For implementation work, follow the approved plan and use test-driven development unless the user explicitly overrides it.

Do not infer product requirements from UI mockups when they conflict with `SPEC.md` or the approved design.

## 2. Scientific purpose

This project is a source-backed historical NEM dispatch reconstruction and PEC counterfactual simulator.

The primary integrity rule is:

> **A plausible-looking price is not success. The model must reproduce or explain the underlying dispatch, network constraints, interconnector flows and price-setting mechanism.**

Never optimise for visual plausibility at the expense of physical or market fidelity.

## 3. Historical data is immutable

Never edit, patch or overwrite raw AEMO data to make tests or prices pass.

Files under `data/raw/` are immutable source artifacts.

If a source file appears wrong:

- verify the source and interval;
- record the discrepancy;
- fix parsing, transformation or model logic if appropriate;
- do not silently correct the source values.

All transformations must be implemented in code and covered by tests when material.

## 4. No price-fitting shortcuts

Forbidden unless explicitly supported by a documented physical/market mechanism:

- arbitrary regional price multipliers;
- hand-tuned flow adjustment factors;
- hidden calibration constants;
- hard-coded expected prices;
- changing bids to improve fit;
- modifying constraint limits solely to match AEMO RRP;
- UI-side pricing formulas.

Code such as `price -= pec_flow * constant` is not an acceptable production market model.

If the model misses the historical price, diagnose the mechanism.

## 5. Validation gate is mandatory

Do not run or present a headline PEC counterfactual for a historical scenario that has not passed historical validation at Grade A or B.

Historical validation must consider:

- source-input reconciliation;
- DUID dispatch;
- interconnector flows;
- energy balance and losses;
- material FCAS interactions where applicable;
- active/binding constraints;
- marginal unit and bid band;
- price-setting mechanism;
- regional prices.

Do not mark a case as passing based on regional RRP alone.

## 6. Whole-NEM solve

The optimisation model must represent the whole NEM case required to reproduce the selected interval.

Do not reduce the solver to only NSW/VIC/SA unless a specific unit test intentionally tests an isolated abstraction.

The user-facing visualisation may focus on NSW/VIC/SA, but QLD/TAS and other interconnectors must remain in the solve when materially relevant.

## 7. Nempy boundary

Nempy is the initial optimisation engine, not the project architecture.

Application code must depend on the project-owned `DispatchEngine` interface rather than scattering direct Nempy calls across modules.

Direct Nempy-specific code belongs inside the Nempy engine adapter and tightly related translation code.

This keeps it possible to replace or compare the engine later without rewriting the PEC model, analysis or UI.

## 8. Module boundaries

Keep the following responsibilities separate:

- `data/`: source retrieval, cache, parsing, manifests, canonicalisation;
- `domain/`: stable model/domain types;
- `engine/`: solver abstraction and engine adapters;
- `historical/`: historical scenario construction/reconstruction;
- `validation/`: actual-vs-model comparison and grading;
- `pec/`: PEC overlay, loop/PST, constraint impact/provenance/confidence;
- `analysis/`: bid stacks, marginal-price evidence, deltas, explanations;
- `web/`: API and presentation.

Do not put AEMO parsing, optimisation, PEC topology modification, validation and UI logic in the same module.

Do not bypass a domain or engine boundary simply because directly reading a CSV or calling Nempy is quicker.

## 9. Capacity versus flow

For PEC, VNI, Heywood and other interconnectors:

- available transfer capability / limit is an input;
- actual MW flow is an optimisation output;
- flow direction is an optimisation output;
- flow may reverse when system conditions reverse;
- solved flow must respect all applicable directional/network constraints.

Never let a UI control directly prescribe a solved interconnector flow in Simple Mode.

## 10. PEC is topology-aware

Do not model PEC as an independent NSW–SA pipe with arbitrary economic flow.

PEC Stage 2 creates an AC loop involving PEC, VNI and Heywood. The counterfactual must account for the source-backed loop relationship and PST treatment appropriate to the model confidence level.

For historical constraints potentially affected by PEC, classify them as:

- `preserve`;
- `recalculate`;
- `replace`.

The classification must be based on physical purpose/contingency/topology, not solely on constraint ID text.

## 11. Future constraint data must not overwrite historical topology blindly

Do not copy an entire 2026/PEC-era constraint library into a 2024 historical case.

Map PEC-related formulations to the historical case by physical purpose. Keep historical non-PEC topology and market conditions unless the counterfactual specifically requires a documented change.

If final/production AEMO PEC formulations become publicly available after provisional code exists, prefer the final AEMO source and update provenance/tests deliberately.

## 12. Counterfactual provenance

Every material counterfactual network/constraint assumption must carry machine-readable provenance including, as applicable:

- source family/document;
- effective date;
- monitored element;
- contingency/physical purpose;
- historical formulation reference;
- counterfactual formulation reference;
- transformation reason;
- confidence;
- source URL or file reference.

Do not hide uncertainty inside implementation comments only.

## 13. Confidence controls output claims

Respect the counterfactual levels defined in `SPEC.md`:

- Level 1: transfer sensitivity;
- Level 2: loop-aware;
- Level 3: constraint-aware PEC.

Do not display a headline modelled counterfactual RRP for a Low-confidence/sensitivity-only result.

Result wording must match confidence.

## 14. Fixed-bid mechanical counterfactual in v1

Historical participant bids and rebids remain fixed for the v1 PEC counterfactual unless the task explicitly belongs to a later behavioural-bidding experiment.

Do not infer strategic rebidding responses automatically.

If a future behavioural model is added, keep it clearly separate from the mechanical PEC counterfactual and label its assumptions.

## 15. Explanation engine must use structured evidence

Do not ask an LLM to infer why a price changed from regional prices alone.

Build structured evidence first, including:

- historical and counterfactual marginal unit/band;
- material DUID dispatch deltas;
- PEC/VNI/Heywood flow changes;
- binding constraints before/after;
- constraint marginal values/slack where available;
- relevant bid-stack displacement;
- confidence limitations.

Only then may an LLM or templated layer turn that evidence into plain-language explanation.

Solver results and explanations must be separately testable.

## 16. Reproducibility

Every frozen historical scenario must be reproducible from manifests and code.

Record relevant:

- AEMO source filenames;
- checksums;
- source coverage;
- parser version;
- project commit;
- Nempy version;
- scenario settings.

Large raw archives and caches are not committed by default. Do commit small manifests, scenario definitions, expected validation results and compact test fixtures.

## 17. Testing rules

Use test-driven development for features and bug fixes where practical:

1. add or identify a failing test;
2. verify it fails for the expected reason;
3. implement the smallest correct change;
4. run focused tests;
5. run the broader affected suite;
6. verify regression/scientific invariants before claiming completion.

Required test families:

- unit;
- integration;
- historical regression;
- counterfactual invariants.

Do not update expected historical results simply because a new implementation changed them. Investigate first.

## 18. Counterfactual invariants

Protect at least these properties:

- no PEC overlay / zero PEC capability reproduces the historical topology result within solver tolerance;
- disabling an interconnector yields zero solved flow on it;
- interconnector flows remain inside applicable limits;
- flow direction can reverse;
- regional energy balance reconciles including losses;
- the solver cannot create unavailable generation;
- removing all PEC-specific changes restores the historical case;
- headline RRP output is blocked when confidence requirements are not met.

## 19. Dependency discipline

Before introducing a new dependency:

- confirm the existing stack cannot reasonably provide the capability;
- prefer maintained, well-documented packages;
- pin or constrain versions appropriately;
- record why it is needed.

Prefer Python 3.11 initially because it is compatible with current Nempy requirements and provides a conservative scientific-Python baseline. Verify the actual environment before enforcing the version in CI.

Do not add Polars, a second optimisation framework, or a frontend framework merely for convenience before the relevant milestone needs it.

## 20. UI rules

The polished dashboard is a later milestone.

When implemented:

- Simple and Advanced modes use the same backend solver/state;
- Simple Mode hides complexity rather than replacing it with heuristics;
- arrows for PEC/VNI/Heywood reverse dynamically according to solved flow;
- capacity is user-controlled, actual flow is not;
- historical and counterfactual states must be visibly distinguishable;
- confidence/validation status must be visible;
- no dispatch, pricing or constraint maths belongs in the frontend.

## 21. Scope discipline

Do not expand v1 into:

- future price forecasting;
- participant strategic bidding simulation;
- full transient/dynamic stability studies;
- exhaustive modelling of all historical NEM days;
- a production replica of proprietary NEMDE;
- a polished dashboard before the modelling pipeline works.

When a tempting feature does not help the current milestone answer its single question, defer it.

## 22. First milestone definition

The first implementation milestone is only:

> Given 28 July 2024 and the 17:00–21:00 NEM-time window, retrieve/cache the required AEMO data, construct a reproducible source manifest, inspect the event, select a diagnostic five-minute interval programmatically, and save a scenario fixture.

Do not implement the PEC dashboard as part of Milestone 1.

Do not implement the PEC counterfactual as part of Milestone 1.

## 23. Completion claims

Before saying a modelling task is complete:

- run the relevant tests;
- report any failed or skipped scientific checks;
- confirm source/provenance completeness;
- confirm validation/confidence requirements;
- distinguish measured AEMO facts from reconstructed/modelled results.

Evidence before assertion.

