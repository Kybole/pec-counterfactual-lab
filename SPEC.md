# PEC Counterfactual Lab — Product & Technical Specification

**Status:** Approved design baseline  
**Design date:** 2026-08-13  
**Primary purpose:** Reconstruct selected historical National Electricity Market (NEM) dispatch intervals with sufficient fidelity to support defensible Project EnergyConnect (PEC) counterfactual analysis.

## 1. Product intent

PEC Counterfactual Lab is an analytical simulator for answering questions such as:

> Given the bids, demand, availability, ramping, FCAS state and network conditions that actually existed in a historical NEM dispatch interval, how would dispatch, interconnector flows, binding constraints and regional prices have changed if a different PEC configuration had been available?

The project is not a price-estimation toy and not an attempt to clone AEMO's proprietary production NEMDE implementation. It is a reproducible, source-backed NEM dispatch reconstruction and counterfactual analysis environment built around public AEMO data and a NEMDE-like optimisation engine.

The user-facing dashboard is a later interface to the validated modelling pipeline, not the first deliverable.

## 2. Core product principles

1. **Historical truth comes first.** A counterfactual is not allowed until the corresponding historical interval passes the validation gate.
2. **Bid-stack-aware pricing.** Counterfactual prices must emerge from dispatch and bid stacks, not from heuristic price-response formulas.
3. **Whole-NEM solve, focused PEC analysis.** The optimisation model covers all five NEM regions. The principal analysis and visualisation focus on NSW, VIC and SA.
4. **Capacity is an input; flow is an output.** PEC, VNI and Heywood available transfer capability may be changed by the user or scenario. Actual MW flow and direction are solved outcomes.
5. **One modelling engine across Simple and Advanced UI modes.** Simple Mode hides complexity. Advanced Mode reveals inputs, constraints, bid stacks and diagnostics. They never use separate pricing logic.
6. **No hidden calibration.** Every material assumption has a source, rationale, provenance record and test.
7. **Uncertainty controls claims.** The system must downgrade result language when topology-sensitive constraints or PEC formulations are unresolved.
8. **Counterfactual participant behaviour is fixed in v1.** Historical bids/rebids remain as submitted. PEC changes the network, not participant strategy.

## 3. Initial analytical programme

### 3.1 First worked event

**28 July 2024, South Australian evening scarcity event**

Initial ingestion window: **17:00–21:00 NEM time**.

The exact first five-minute diagnostic interval is selected programmatically after ingestion using event diagnostics, including:

- maximum SA RRP;
- largest NSW–SA regional price separation;
- interconnector headroom;
- material binding constraints;
- high-priced dispatched bid bands;
- diagnostic clarity for a PEC counterfactual.

The selected interval becomes a frozen regression fixture.

### 3.2 Validation suite after the first event

The intended historical suite is:

1. **28 Jul 2024** — SA scarcity / import-constrained event.
2. **23 Sep 2024** — SA event with different constraint substitution behaviour.
3. **30 Jul 2024** — richer bidding, battery and multi-region volatility case.
4. **5 Aug 2024** — broad NEM scarcity case where added transmission may provide limited price relief.
5. **2 Jul 2025** — PEC Stage 1 to hypothetical full Stage 2 incremental case.

These scenarios are chosen to test different network and economic regimes, not merely the highest price outcomes.

## 4. System architecture

```text
AEMO historical sources
        |
        v
HistoricalInputLoader
        |
        v
CanonicalCase
        |
        v
ScenarioBuilder
        |
        +----------------------+
        |                      |
        v                      v
Historical solver       PECOverlayBuilder
        |                      |
        v                      v
HistoricalResult       CounterfactualCase
        |                      |
        |                      v
        |                  Solver
        |                      |
        +----------+-----------+
                   v
                Compare
                   |
                   v
          Analysis / explanation
                   |
                   v
              Dashboard / API
```

### 4.1 Repository shape

```text
pec-counterfactual-lab/
├── AGENTS.md
├── SPEC.md
├── README.md
├── pyproject.toml
├── src/pec_lab/
│   ├── cli/
│   ├── data/
│   ├── domain/
│   ├── engine/
│   ├── historical/
│   ├── validation/
│   ├── pec/
│   ├── analysis/
│   └── web/
├── data/
│   ├── raw/
│   ├── canonical/
│   └── cache/
├── scenarios/
└── tests/
    ├── unit/
    ├── integration/
    ├── regression/
    └── fixtures/
```

### 4.2 Module responsibilities

#### `data/`
Owns AEMO/NEMWeb access, source caching, parsing, checksums, manifests and conversion into stable internal schemas. It does not contain PEC counterfactual logic.

#### `domain/`
Owns stable project concepts such as `Scenario`, `DispatchCase`, `UnitBid`, `DispatchUnit`, `Interconnector`, `GenericConstraint`, `RegionalDemand` and provenance objects.

#### `engine/`
Defines the optimisation abstraction. The initial implementation is `NempyDispatchEngine`; consumers depend on a project-owned `DispatchEngine` interface rather than directly on Nempy APIs.

#### `historical/`
Builds untouched historical cases and reconstructs historical dispatch.

#### `validation/`
Compares reconstructed results with AEMO actual outputs and enforces the historical validation gate.

#### `pec/`
Owns the PEC network overlay, loop relationship, PST treatment, topology-sensitive constraint impact classification, constraint provenance and counterfactual confidence grading.

#### `analysis/`
Creates bid-stack comparisons, dispatch deltas, price-formation evidence and structured causal explanations from solved results.

#### `web/`
Contains API and dashboard presentation only. It may not implement independent market-pricing or flow equations.

## 5. Data architecture

### 5.1 Authoritative source hierarchy

For historical market state and dispatch reconstruction, prefer:

1. **AEMO NEMDE historical interval files** for interval-specific NEMDE inputs and solved data available through the public archive.
2. **AEMO MMS/NEMWeb historical data** for bids, dispatch outputs, constraint definitions/results, interconnector results, demand and metadata.
3. **Nempy historical-input loaders** as a supported ingestion/reconstruction mechanism over AEMO public data.

Third-party commentary may help select or interpret events but must not override AEMO market data in the solver.

### 5.2 Raw data immutability

`data/raw/` is immutable source material. Downloaded AEMO files must never be edited manually.

Every source file stored for a scenario must have manifest metadata including, where available:

- original filename;
- source URL or source family;
- download timestamp;
- SHA-256 checksum;
- relevant interval/date coverage;
- parser version;
- project commit hash;
- Nempy version when used.

### 5.3 Canonical layer

Raw source formats are normalised into stable project-owned Parquet/structured datasets such as:

```text
units.parquet
energy_bids.parquet
fcas_bids.parquet
initial_conditions.parquet
demand.parquet
interconnectors.parquet
loss_functions.parquet
constraints.parquet
constraint_terms.parquet
actual_dispatch.parquet
actual_prices.parquet
actual_interconnectors.parquet
```

AEMO schema changes must be isolated inside adapters rather than propagated through the solver and dashboard.

### 5.4 Historical scenario fixture

A frozen interval should be reproducible from a structure similar to:

```text
scenarios/2024-07-28-sa-scarcity/<interval>/
├── scenario.yaml
├── source_manifest.json
├── historical/
├── actual/
└── validation/
```

Generated scenario fixtures may reference immutable shared raw files instead of duplicating large source archives.

### 5.5 Storage policy

Large downloaded source archives and generated caches must not be committed to Git by default. Git should contain code, small manifests, scenario definitions, validation expectations and compact fixtures necessary for tests. Large AEMO archives remain reproducibly downloadable/cacheable.

## 6. Historical dispatch engine

### 6.1 Solver choice

Use **Nempy** as the initial NEM dispatch modelling engine, behind a project-owned adapter.

The adapter interface should expose behaviour equivalent to:

```text
solve(case) -> DispatchResult
```

`DispatchResult` must provide at minimum:

- regional energy prices;
- DUID dispatch targets;
- FCAS outcomes where modelled;
- interconnector flows;
- losses;
- binding/active constraint state;
- constraint violations/penalty information where relevant;
- sufficient metadata for bid-stack and marginal-price analysis.

### 6.2 Whole-NEM model

Historical and PEC counterfactual solves cover QLD, NSW, VIC, SA and TAS and all material interconnectors represented by the reconstructed case.

The model must not treat NSW, VIC and SA as an isolated three-region market merely because PEC analysis is focused there.

### 6.3 Historical inputs

The detailed historical reconstruction should include all features required to explain the selected interval, expected to include:

- energy price and volume bids;
- unit availability;
- initial MW;
- ramp rates;
- UIGF/renewable availability where applicable;
- fast-start state where applicable;
- FCAS bids and co-optimisation when material;
- regional demand;
- interconnector definitions and initial conditions;
- dynamic or relevant loss treatment;
- active generic constraints and their interval RHS/LHS terms;
- constraint violation penalty behaviour where required.

Features may be introduced incrementally during reconstruction, but the validation gate determines whether the resulting model is sufficiently complete for PEC analysis.

## 7. Historical validation gate

A PEC counterfactual is prohibited until the historical reconstruction passes.

### 7.1 Input reconciliation

Material historical inputs must reconcile with AEMO source data. Unexplained input discrepancies are a hard stop.

### 7.2 Dispatch reconciliation

Initial validation targets are:

- regional energy balance reconciled after modelled losses;
- large/material DUID dispatch within approximately ±5 MW or ±2%, whichever is larger, unless an explained modelling difference applies;
- portfolio-wide dispatch MAE target below approximately 5 MW per DUID;
- materially dispatched units reproduced at greater than 95%;
- material interconnector flows within approximately ±10 MW;
- FCAS dispatch within approximately ±5 MW where economically/security material.

These are diagnostic starting thresholds, not a substitute for mechanism validation.

### 7.3 Economic significance

Validation must separately flag errors involving:

- the marginal unit;
- marginal bid bands;
- high-priced bands;
- units materially affecting a binding constraint;
- major interconnector or loss differences.

A small aggregate MW error is not sufficient if the model uses the wrong price-setting mechanism.

### 7.4 Constraint validation

For every material network/security constraint, report:

- constraint ID;
- LHS;
- RHS;
- slack;
- binding/active state;
- marginal value if available;
- contributing unit/interconnector/region terms.

Every constraint that materially determines the historical dispatch must either be reproduced or its absence explicitly explained.

### 7.5 Price-formation validation grades

**Grade A** — same price-setting mechanism and essentially the same regional price outcome.  
**Grade B** — same economic/constraint mechanism with modest numerical differences.  
**Grade C** — dispatch broadly matches but the marginal unit, marginal band or price mechanism materially differs.  
**Fail** — materially different network logic, dispatch or price formation.

A PEC counterfactual may proceed only for **Grade A or Grade B** historical cases.

The flagship case should ultimately target Grade A.

### 7.6 Anti-calibration rule

Do not alter historical bids, demand, availability, outages, physical limits or other source inputs merely to make the reconstructed RRP match AEMO.

Differences must be diagnosed through missing/incorrect model mechanics, parsing, timing, losses, FCAS co-optimisation, ramping, constraint treatment, tie-breaking, fast-start behaviour, penalty factors or other documented mechanisms.

## 8. PEC counterfactual model

### 8.1 Counterfactual question

V1 answers a **mechanical counterfactual**:

> Keeping historical market participant bids and historical non-PEC market conditions fixed, what would the solved dispatch have been under the specified PEC network configuration?

V1 does not model how participants might have bid or rebid differently had PEC existed.

### 8.2 Topology-aware overlay

PEC must not be represented as an independent price-arbitrage pipe.

The overlay must consider the AC loop involving:

- PEC: NSW ↔ SA;
- VNI: NSW ↔ VIC;
- Heywood: VIC ↔ SA.

Available transfer capability is a scenario input. Direction and actual flow are solver outputs.

### 8.3 Constraint impact classification

Material historical constraints are classified as:

- **Preserve** — PEC does not materially change the protected physical relationship.
- **Recalculate** — PEC changes coefficients, RHS or flow distribution but the same physical limit remains relevant.
- **Replace** — the PEC-era topology requires a materially different formulation.

The classifier must consider the monitored element, contingency, physical purpose and whether PEC changes the relevant flow distribution.

### 8.4 PEC loop and PST

The counterfactual model must support a source-backed PEC loop/load-flow relationship and phase-shifting transformer treatment.

As of the design date, AEMO's PEC market-integration constraint-formulation changes are still in consultation and Stage 2 is planned for NEMDE representation from 1 October 2026. Provisional PEC formulations must therefore be clearly identified and later replaced by final/production AEMO formulations where public source data becomes available.

Do not import the entire future NEM constraint library into a historical year. Transplant only the PEC-related physics/formulations needed for the counterfactual and map them to the historical physical network case.

### 8.5 Constraint provenance

Every preserved, recalculated, replaced or newly introduced counterfactual constraint must record:

- historical source/provenance;
- counterfactual source/provenance;
- monitored element;
- contingency/physical purpose where available;
- transformation/classification reason;
- confidence level;
- evidence/source reference.

### 8.6 Counterfactual confidence

Three analytical levels are supported:

**Level 1 — Transfer sensitivity**  
PEC transfer capability is introduced for economic sensitivity. No headline counterfactual RRP may be presented.

**Level 2 — Loop-aware**  
Adds PEC/VNI/Heywood loop physics and PST behaviour. Results remain indicative if material topology-sensitive security constraints are unresolved.

**Level 3 — Constraint-aware PEC**  
All material PEC-affected constraints are source-backed or documented to an acceptable confidence level. Only this level may produce a headline modelled PEC counterfactual RRP.

Counterfactual result confidence is shown as:

- **High** — loop and all material affected constraints are source-backed;
- **Medium** — loop is source-backed and material approximations are documented and bounded;
- **Low** — sensitivity analysis only.

A headline counterfactual RRP requires historical Grade A/B and counterfactual High/Medium confidence.

## 9. Comparison outputs

For each validated historical/counterfactual pair, the system should produce:

### 9.1 Regional outcomes

- NSW, VIC, SA, QLD and TAS RRPs;
- price deltas;
- regional generation and load balance;
- imports/exports.

### 9.2 Interconnector outcomes

At minimum:

- PEC flow and direction;
- VNI flow and direction;
- Heywood flow and direction;
- Murraylink where relevant;
- other NEM interconnectors needed for whole-NEM reconciliation;
- available limit, actual flow, utilisation and headroom.

### 9.3 Dispatch changes

- DUID historical target;
- counterfactual target;
- MW delta;
- bid band/marginal status;
- material generation/load changes by region and technology.

### 9.4 Bid-stack comparison

Show historical and counterfactual effective bid-stack position, including which high-priced bands were displaced or newly required.

### 9.5 Constraint changes

Show:

- historically binding constraints;
- constraints that cease binding;
- newly binding constraints;
- PEC-related loop/security constraints;
- slack and marginal values where available;
- provenance/confidence.

### 9.6 Explanation evidence

The explanation layer must be generated from structured solved evidence, not free-form inference from displayed prices alone.

An explanation evidence object should contain facts such as:

- change in PEC/VNI/Heywood flows;
- marginal unit/band before and after;
- DUID dispatch deltas;
- binding constraints before and after;
- price deltas;
- confidence limitations.

An LLM may translate this evidence into prose, but it may not invent unsupported causal claims.

## 10. User interface — later phase

### 10.1 Shared model

Simple and Advanced modes use the same backend result and scenario state.

### 10.2 Simple Mode

Primary mental model:

> Scenario → available network capacity → solved directional flows → regional price/dispatch outcomes.

The central NSW–VIC–SA network diagram must dynamically reverse arrows according to solved flow direction.

The user controls availability/conditions, not actual interconnector flow.

### 10.3 Advanced Mode

Retains the same central network canvas while progressively exposing:

- historical vs counterfactual view;
- regional demand changes;
- generator/renewable availability;
- bid-stack detail;
- PEC/VNI/Heywood limits;
- PST settings;
- constraint sets and provenance;
- dispatch changes;
- price formation;
- settlement-residue diagnostics where implemented;
- confidence and validation status.

### 10.4 Validation-first navigation

A preferred user workflow is:

```text
Historical reconstruction
        |
        v
Validation grade / diagnostics
        |
     PASS A/B
        |
        v
Add PEC counterfactual
        |
        v
Historical vs PEC comparison
```

The UI should not imply a counterfactual is trustworthy if the historical case failed validation.

## 11. Technology direction

### Modelling/backend

- Python, targeting a version compatible with the selected Nempy release; Python 3.11 is the preferred initial target unless dependency verification requires otherwise.
- Nempy as initial dispatch engine.
- pandas/PyArrow/Parquet for model-facing historical data; avoid adding a second dataframe stack unless justified.
- FastAPI for a later web/API boundary if a separate frontend is introduced.

### Frontend

For the final interactive application, prefer React + TypeScript rather than embedding dispatch logic in a Python dashboard framework.

Streamlit is not the target production UI unless explicitly chosen later for a throwaway diagnostic prototype.

### Repository

Use one repository for modelling code, API, UI, scenario manifests and tests until scale provides a concrete reason to split packages.

## 12. Testing strategy

### 12.1 Unit tests

Cover isolated mechanics such as:

- bid parsing;
- interval selection;
- sign conventions;
- energy balance calculations;
- loss calculations;
- generic constraint evaluation;
- PEC loop calculations;
- PST transformations;
- constraint impact classification;
- provenance;
- confidence grading.

### 12.2 Integration tests

Verify end-to-end boundaries such as:

- AEMO source → canonical data;
- canonical scenario → Nempy case;
- Nempy solve → `DispatchResult`;
- validated historical result → PEC overlay → counterfactual result.

### 12.3 Historical regression tests

Every validated flagship interval becomes a permanent regression fixture.

A change that improves one event but breaks another must fail CI until understood.

### 12.4 Counterfactual invariants

At minimum:

- zero PEC capacity reproduces the non-PEC topology result within expected solver tolerance;
- disabling an interconnector forces zero solved flow on that interconnector;
- solved flow never exceeds the configured directional/physical limit;
- regional energy balances reconcile with generation, load, imports/exports and losses;
- the model cannot create generation not present in the feasible supply set;
- flow direction can reverse when economics/topology reverse;
- removing all PEC overlay changes returns the historical case;
- confidence gates prevent headline RRP claims when required topology-sensitive constraints are unresolved.

## 13. Scientific safeguards

The following are hard requirements:

- historical AEMO source data is immutable;
- a regional price match alone is not validation;
- no unexplained correction factors or calibration constants;
- counterfactual inputs require provenance;
- uncertainty must be visible in result language;
- an LLM may explain structured evidence but must not solve the market independently;
- solver logic and explanation logic remain separately testable;
- all material claims should be traceable to model results and source data.

## 14. Explicit v1 exclusions

V1 does not attempt to:

- predict future NEM prices;
- model strategic or behavioural rebidding in response to PEC;
- claim exact equivalence with AEMO's proprietary production NEMDE;
- model every historical interval or every NEM event;
- implement detailed transient/dynamic stability simulation;
- expose every Nempy or AEMO parameter in the dashboard;
- build the polished public dashboard before the historical + PEC modelling pipeline passes its first end-to-end case.

## 15. Delivery milestones

### Milestone 1 — Event ingestion and interval selection

Given 28 July 2024 and the 17:00–21:00 window:

- retrieve/cache required AEMO data;
- construct source manifest;
- produce event diagnostics;
- select a diagnostic five-minute interval programmatically;
- freeze a scenario fixture.

No PEC modelling is required.

### Milestone 2 — Historical reconstruction

- construct the detailed whole-NEM Nempy case;
- solve the selected interval;
- reconcile dispatch, flows, constraints and prices;
- produce the validation report and grade.

### Milestone 3 — PEC overlay framework

- implement PEC interconnector representation;
- implement loop/PST abstraction;
- classify affected constraints;
- implement provenance and confidence gates;
- run Level 1/2 sensitivities.

### Milestone 4 — Constraint-aware PEC counterfactual

- source/map final or best-available PEC-era constraint formulations;
- replace/recalculate material affected constraints;
- reach Level 3 counterfactual confidence where evidence permits;
- produce the first historical-vs-PEC comparison.

### Milestone 5 — Additional validation scenarios

Add the other selected event classes as regression cases.

### Milestone 6 — Interactive application

Build the shared Simple/Advanced frontend around the validated backend model.

## 16. Acceptance criteria for the first PEC result

The first headline PEC counterfactual result is complete only when:

1. the historical interval is Grade A or B;
2. critical historical constraints and price formation are explained;
3. the PEC overlay is topology-aware;
4. all material PEC-affected constraints are classified with provenance;
5. the counterfactual reaches High or Medium confidence;
6. whole-NEM energy balance reconciles;
7. all interconnector directions/flows obey limits;
8. bid-stack and marginal-price changes are identifiable;
9. historical and counterfactual results are reproducible from source manifests;
10. regression and invariant tests pass.

## 17. Primary technical references

- AEMO Project EnergyConnect — Market Integration project: https://www.aemo.com.au/initiatives/major-programs/nem-reform-program/nem-reform-program-initiatives/project-energyconnect-market-integration-project
- AEMO PEC-MI Constraint Formulation Guidelines consultation: https://www.aemo.com.au/consultations/current-and-closed-consultations/pec-mi-constraint-formulation-guidelines-consultation
- AEMO MMS data: https://www.aemo.com.au/energy-systems/electricity/national-electricity-market-nem/data-nem/market-management-system-mms-data
- Nempy documentation: https://nempy.readthedocs.io/
- Nempy historical inputs: https://nempy.readthedocs.io/en/latest/historical.html
- Nempy examples: https://nempy.readthedocs.io/en/latest/examples.html
- Nempy package: https://pypi.org/project/nempy/

