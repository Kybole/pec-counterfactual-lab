# PEC Counterfactual Lab — Approved Design

**Date:** 2026-08-13  
**Status:** Approved for specification handoff; implementation plan follows user review of the written specification.

## Problem

A simplified PEC dashboard that maps interconnector capacity directly to estimated regional price changes is not analytically useful enough. Regional prices depend on the actual bid stack, dispatch, FCAS interactions, losses and network constraints. PEC also creates a coupled NSW–VIC–SA AC transmission loop, so its effect cannot be represented as an independent NSW–SA pipe.

The project therefore starts by reproducing real historical NEM dispatch intervals and only then introduces PEC as a controlled counterfactual network change.

## Product direction

Build a **PEC Counterfactual Lab** with three sequential layers:

1. **Historical reconstruction** — recreate selected five-minute NEM dispatch intervals from public AEMO data using a NEMDE-like optimisation model.
2. **PEC counterfactual** — clone a validated historical case, keep historical participant behaviour fixed, add a topology-aware PEC configuration and re-solve.
3. **Interactive dashboard** — expose the validated model through Simple and Advanced modes sharing the same backend engine.

The dashboard is not the initial deliverable.

## Initial scenario programme

Start with 28 July 2024, using the 17:00–21:00 NEM-time event window. Ingest the whole window first and select the first diagnostic five-minute interval programmatically based on high price, price separation, interconnector headroom, binding constraints and bid-stack clarity.

After the first case, add:

- 23 September 2024;
- 30 July 2024;
- 5 August 2024;
- 2 July 2025.

The suite deliberately spans different scarcity and constraint regimes.

## Data design

Use AEMO NEMDE historical files and MMS/NEMWeb data as authoritative historical sources. Nempy historical loaders may perform supported retrieval and parsing.

Data moves through four layers:

```text
immutable raw AEMO source
        -> canonical project schema
        -> frozen scenario fixture
        -> solver / validation results
```

Raw files are immutable. Scenario manifests record checksums, source coverage, parser/version metadata and project provenance. Large AEMO archives remain cacheable/downloadable rather than committed to Git.

## Solver design

Use Nempy as the initial solver behind a project-owned `DispatchEngine` interface.

Solve the whole NEM, even though the principal visual analysis focuses on NSW, VIC and SA. QLD/TAS and other interconnectors may affect the marginal dispatch and therefore cannot be omitted from the optimisation merely for visual simplicity.

The historical reconstruction should progressively include the features necessary to explain the selected interval: energy bids, availability, ramping, initial conditions, renewable/UIGF treatment, fast start, FCAS when material, interconnectors/losses, generic constraints and penalty/violation mechanics where required.

## Historical validation gate

The counterfactual is blocked until the historical case passes.

Validation covers:

- input reconciliation;
- DUID dispatch;
- regional energy balance and losses;
- interconnector flows;
- material FCAS outcomes;
- active/binding generic constraints;
- marginal unit and bid band;
- price-setting mechanism;
- regional RRPs.

Grades:

- **A:** same price-setting mechanism and essentially the same price result;
- **B:** same mechanism with modest numerical differences;
- **C:** broad dispatch match but material marginal/price difference;
- **Fail:** materially different dispatch/network/price mechanism.

PEC analysis requires Grade A or B.

Do not calibrate historical inputs to make RRP match. Diagnose missing mechanics instead.

## PEC counterfactual design

The v1 counterfactual is mechanical: historical bids and participant behaviour are fixed.

PEC is added as a topology-aware network overlay. Capacity is an input; actual MW and direction are solved outputs.

Because full PEC Stage 2 forms an AC loop involving PEC, VNI and Heywood, the model must support the relevant loop relationship and PST treatment.

Historical constraints potentially affected by PEC are classified:

- preserve;
- recalculate;
- replace.

Classification is by physical purpose, monitored element, contingency and topology impact, not by superficial constraint-name matching.

Do not transplant an entire future constraint library into the historical case. Transplant/map only PEC-related physical formulations required for the counterfactual.

Every material counterfactual formulation carries provenance and confidence.

## Counterfactual confidence

- **Level 1 — transfer sensitivity:** additional economic transfer capability only; no headline RRP.
- **Level 2 — loop-aware:** PEC/VNI/Heywood loop and PST represented; result remains indicative if affected security constraints are unresolved.
- **Level 3 — constraint-aware PEC:** material PEC-affected constraints are source-backed/documented sufficiently for a headline counterfactual RRP.

Confidence is High, Medium or Low. Headline RRP requires historical Grade A/B and counterfactual High/Medium.

As of 13 August 2026, AEMO's PEC market-integration constraint-formulation changes remain in consultation and Stage 2 NEMDE representation is planned for 1 October 2026. The architecture therefore supports provisional formulations with explicit provenance and later replacement by final/production AEMO formulations.

## Analysis outputs

Compare historical and PEC cases across:

- regional RRPs;
- DUID dispatch;
- bid-stack position and marginal bands;
- interconnector flow/direction/utilisation/headroom;
- binding constraints before and after;
- generation/import/export changes;
- structured causal evidence explaining price formation.

The explanation engine consumes structured solved evidence. It does not infer causal claims from prices alone.

## UI design

Simple and Advanced UI modes share one model and one scenario state.

**Simple Mode** teaches:

> scenario conditions -> available transmission -> solved directional flows -> dispatch/price outcome.

PEC, VNI and Heywood arrows reverse dynamically. The user sets availability/capacity, not actual flow.

**Advanced Mode** retains the same network canvas and reveals demand, supply availability, bid stacks, PST/loop mechanics, constraints, provenance, dispatch changes, price formation and confidence diagnostics.

The UI is built only after the core historical/PEC model works.

## Repository boundaries

Use one repository with focused modules:

```text
data/        AEMO retrieval, parsing, manifests, canonicalisation
domain/      stable domain types
engine/      DispatchEngine + Nempy adapter
historical/  historical case construction
validation/  actual-vs-reconstruction validation
pec/         PEC overlay, loop/PST, constraint impact/provenance/confidence
analysis/    bid stacks, deltas, price formation, explanations
web/         later API/UI only
```

Presentation code may not contain independent pricing/dispatch equations.

## Testing design

Use:

- unit tests for isolated mechanics;
- integration tests for source -> canonical -> solve boundaries;
- historical regression fixtures for every validated event;
- counterfactual invariants for physical/scientific properties.

Core invariants include zero-PEC restoration, no flow on disabled interconnectors, limit compliance, reversible flow direction, whole-NEM energy balance, no creation of unavailable generation and confidence gating of headline outputs.

## Scope exclusions

V1 excludes:

- future price forecasting;
- strategic rebidding responses to PEC;
- exact production-NEMDE equivalence claims;
- exhaustive historical-event coverage;
- detailed dynamic/transient stability simulation;
- a polished dashboard before the modelling pipeline is validated.

## Delivery sequence

1. **Event ingestion:** 28 Jul 2024, 17:00–21:00, source manifest and interval selection.
2. **Historical reconstruction:** whole-NEM Nempy solve and validation grade.
3. **PEC overlay:** topology-aware PEC, loop/PST abstraction, constraint classification/provenance, Level 1/2 analysis.
4. **Constraint-aware PEC:** map/source material affected PEC-era constraints and produce the first defensible counterfactual.
5. **Regression event suite:** add the other event regimes.
6. **Interactive app:** build Simple and Advanced modes over the validated backend.

## Decision summary

The project deliberately optimises for analytical credibility before UI speed. A model that cannot explain the historical dispatch is not permitted to claim what PEC would have changed.

