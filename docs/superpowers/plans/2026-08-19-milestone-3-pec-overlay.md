# Milestone 3 — PEC Overlay Framework Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the PEC counterfactual overlay framework (PEC interconnector representation, loop/PST abstraction, constraint impact classification, provenance and confidence gates) and run Level 1/2 sensitivities of the frozen 2024-07-28 20:10 interval, delivered as a `pec-compare` CLI plus a self-contained HTML comparison report.

**Architecture:** A new `pec/` module transforms the historical case into a counterfactual case in engine-agnostic domain terms (`OverlayAdditions`); the nempy adapter gains one seam that translates those additions into nempy input frames. Classification/provenance/confidence are pure-data layers over the frozen fixture. Comparison outputs follow SPEC §9; the report follows the Milestone 2 self-contained HTML pattern. Design doc: `docs/superpowers/specs/2026-08-19-milestone-3-pec-overlay-design.md` (read it first — it carries the source-backed parameters and their citations).

**Tech Stack:** Python 3.11, nempy 3.0.3 (CBC), pandas/pyarrow, matplotlib (already a dep), pytest.

## Global Constraints

- Python `>=3.11,<3.12`. No new dependencies for this milestone.
- `data/raw/` immutable; frozen fixture files under `scenarios/2024-07-28-sa-scarcity/2010/` stay byte-identical. All new outputs go to a new generated `pec/` subdirectory.
- No price-fitting shortcuts (AGENTS §4): every numeric overlay parameter must trace to a `ProvenanceRecord` citing a public source or a documented bounded approximation. No constant may exist to improve price fit.
- Whole-NEM solve retained (AGENTS §6). Fixed historical bids (SPEC §8.1); no behavioural rebidding.
- Nempy-specific code only in `engine/nempy_engine.py` (AGENTS §7). No nempy imports in `pec/`.
- Capacity is an input; solved flow/direction are outputs (AGENTS §9). No UI control or config value may prescribe a solved flow.
- Headline counterfactual RRP is structurally blocked in this milestone (Level 3 + historical A/B + High/Medium confidence required; Level 3 is Milestone 4). Result wording must match confidence (AGENTS §13): Level 1 = "sensitivity", Level 2 = "indicative — loop-aware".
- Capability 0 ⇔ PEC out of service ⇔ no loop constraint (design decision; makes the SPEC §12.4 zero-capability invariant well-defined at both levels).
- TDD for every task. Real-solve tests live in `tests/regression/` behind the existing skip-if-missing local-data guards (`real_aemo` marker convention).
- Interval string format for nempy: `'%Y/%m/%d %H:%M:%S'`.

**Source-backed Stage 2 parameters (from the design doc — copy verbatim, cite in provenance):**
- PEC capability ±800 MW NSW1↔SA1 (AEMO Interconnector Capabilities 2024 §2.7).
- Heywood uplift ±750 MW under Stage 2 (same document §2.7.1).
- Combined Heywood+PEC limit: 1,300 MW import into SA / 1,450 MW export (AEMO PEC Market Integration information session, 2026).
- Loop flow equality: `PEC + c1·VNI + c2·Heywood = PST(φ)`, always binding (AEMO PEC Market Integration Directions Paper 2022; ACIL Allen 2023).
- Coefficients, no-outage case (ACIL Allen 2023 Table 1.1): c1(VNI)=0.1410, c2(Heywood)=0.8073 at PST 0°; PST offset presets: −6.73° → −20.9260 MW, 0° → +73.7164 MW, 8° → +186.6568 MW.
- Caveat recorded in every loop provenance record: this is AEMO's published approximation, "not yet proven in NEMDE" at publication; replace with production Stage 2 formulations when public (late 2026).

**Existing seams this plan builds on (verified against current source):**
- `HistoricalCaseSource`, `DispatchResult` in `src/pec_lab/domain/results.py`.
- `DispatchEngine.solve_historical(case)` protocol in `src/pec_lab/engine/interface.py`.
- Engine internals: `_apply_network(market, interconnector_inputs, interconnector_definitions)` sets interconnectors + losses; `_apply_generic_constraints` sets `generic_rhs` (columns `set`, `rhs`, `type`) and links unit/interconnector LHS frames (`set`, `interconnector`, `coefficient`).
- `reconstruct_historical(config)` / `load_model_result(model_dir)` in `src/pec_lab/historical/reconstruction.py`; DB reuse verification via `verify_solver_database_reuse`.
- `_GENERATED_OUTPUT_DIRS` in `src/pec_lab/historical/scenario_builder.py` (currently `model`, `validation`).
- CLI pattern: `src/pec_lab/cli/reconstruct.py` (argparse + `assert_clean_generation_inputs()`).
- Report pattern: `src/pec_lab/validation/report.py` (Agg backend, base64 PNG, `_jsonable` sanitisation, fail-closed `generation_code_commit()`).

---

### Task 1: PEC domain types + sourced Stage 2 parameters

**Files:**
- Create: `src/pec_lab/domain/pec.py`
- Create: `src/pec_lab/pec/__init__.py`, `src/pec_lab/pec/parameters.py`
- Test: `tests/unit/test_pec_domain.py`, `tests/unit/test_pec_parameters.py`

**Interfaces:**
- Produces (domain — no pandas, no nempy):

```python
# domain/pec.py
from dataclasses import dataclass, field
from typing import Literal

@dataclass(frozen=True)
class ProvenanceRecord:                      # SPEC §8.5 / AGENTS §12
    assumption: str                          # e.g. "pec_capability_mw"
    value: str                               # rendered value, e.g. "800"
    source_family: str                       # e.g. "aemo_interconnector_capabilities"
    source_document: str                     # human-readable title
    source_url: str
    effective_basis: str                     # e.g. "PEC Stage 2 (provisional, pre-production)"
    physical_purpose: str
    transformation_reason: str               # why this applies to the 2024 case
    confidence: Literal["high", "medium", "low"]

@dataclass(frozen=True)
class PecOverlaySpec:
    level: Literal[1, 2]
    capability_mw: float                     # symmetric bidirectional; 0 = out of service
    pst_offset_mw: float
    loop_coefficient_vni: float
    loop_coefficient_heywood: float
    heywood_limit_mw: float                  # Stage 2 uplift, applied at Level 2 only
    combined_import_limit_mw: float          # into SA, applied at Level 2 only
    combined_export_limit_mw: float          # out of SA, applied at Level 2 only
    provenance: tuple[ProvenanceRecord, ...]

    def __post_init__(self):                 # fail closed on nonsense
        if self.level not in (1, 2): raise ValueError(...)
        if self.capability_mw < 0: raise ValueError(...)
        if not self.provenance: raise ValueError("overlay spec requires provenance")

@dataclass(frozen=True)
class OverlayInterconnector:
    interconnector: str                      # "PEC"
    from_region: str                         # "NSW1"
    to_region: str                           # "SA1"  (positive flow = into SA)
    min_flow: float
    max_flow: float

@dataclass(frozen=True)
class OverlayGenericConstraint:
    set_name: str                            # e.g. "PEC_LOOP_FLOW"
    constraint_type: Literal["=", "<=", ">="]
    rhs: float
    interconnector_coefficients: tuple[tuple[str, float], ...]  # (interconnector_id, coeff)

@dataclass(frozen=True)
class OverlayAdditions:                      # what the engine seam consumes
    interconnectors: tuple[OverlayInterconnector, ...]
    generic_constraints: tuple[OverlayGenericConstraint, ...]
    interconnector_limit_overrides: tuple[tuple[str, float, float], ...]  # (id, min, max)
```

- Produces (parameters):

```python
# pec/parameters.py
PST_PRESETS_MW = {"-6.73deg": -20.9260, "0deg": 73.7164, "8deg": 186.6568}
LOOP_COEFFICIENT_VNI = 0.1410
LOOP_COEFFICIENT_HEYWOOD = 0.8073
PEC_CAPABILITY_MW = 800.0
HEYWOOD_STAGE2_LIMIT_MW = 750.0
COMBINED_IMPORT_LIMIT_MW = 1300.0
COMBINED_EXPORT_LIMIT_MW = 1450.0

def stage2_provenance() -> tuple[ProvenanceRecord, ...]: ...
def stage2_overlay_spec(level: int, capability_mw: float = 800.0,
                        pst_preset: str = "0deg") -> PecOverlaySpec: ...
```

Every constant above gets its own `ProvenanceRecord` with the exact citation from the design doc, including the "provisional approximation, replace when production formulations are public" caveat on the three loop parameters. Unknown `pst_preset` raises `KeyError` with the valid options.

- [ ] **Step 1: Write failing tests.** `test_pec_domain.py`: spec rejects level 3, negative capability, empty provenance; dataclasses frozen. `test_pec_parameters.py`:

```python
def test_stage2_spec_carries_provenance_for_every_material_assumption():
    spec = stage2_overlay_spec(level=2)
    assumptions = {p.assumption for p in spec.provenance}
    assert {"pec_capability_mw", "loop_coefficient_vni", "loop_coefficient_heywood",
            "pst_offset_mw", "heywood_limit_mw",
            "combined_import_limit_mw", "combined_export_limit_mw"} <= assumptions
    assert all(p.source_url for p in spec.provenance)

def test_loop_parameters_marked_provisional_low_or_medium_confidence():
    spec = stage2_overlay_spec(level=2)
    loop = [p for p in spec.provenance if "loop" in p.assumption or p.assumption == "pst_offset_mw"]
    assert loop and all("provisional" in p.effective_basis.lower() for p in loop)
```

- [ ] **Step 2: Run, confirm fail** (`.venv\Scripts\python.exe -m pytest tests/unit/test_pec_domain.py tests/unit/test_pec_parameters.py -q` → ModuleNotFoundError).
- [ ] **Step 3: Implement both modules; tests green.**
- [ ] **Step 4: Commit** (`feat: add PEC overlay domain types and sourced Stage 2 parameters`).

### Task 2: Overlay builder

**Files:**
- Create: `src/pec_lab/pec/overlay.py`
- Test: `tests/unit/test_pec_overlay.py`

**Interfaces:**
- Consumes: `PecOverlaySpec`, domain types from Task 1.
- Produces:

```python
# pec/overlay.py
PEC_INTERCONNECTOR_ID = "PEC"
VNI_INTERCONNECTOR_ID = "VIC1-NSW1"   # nempy id for VNI
HEYWOOD_INTERCONNECTOR_ID = "V-SA"    # nempy id for Heywood

def build_overlay(spec: PecOverlaySpec) -> OverlayAdditions: ...
```

Behaviour:
- `capability_mw == 0` → `OverlayAdditions((), (), ())` at **both** levels (out of service ⇒ no line, no loop, no limit changes).
- Level 1 → one `OverlayInterconnector("PEC", "NSW1", "SA1", -cap, +cap)`; no constraints, no overrides.
- Level 2 → the Level 1 interconnector, plus:
  - `PEC_LOOP_FLOW`: type `=`, rhs `spec.pst_offset_mw`, coefficients `(("PEC", 1.0), ("VIC1-NSW1", c1_signed), ("V-SA", c2_signed))`;
  - `PEC_HY_COMBINED_IMPORT`: type `<=`, rhs 1300, coefficients `(("PEC", 1.0), ("V-SA", 1.0))` (both registered positive toward SA);
  - `PEC_HY_COMBINED_EXPORT`: type `>=`, rhs −1450, same coefficients;
  - limit override `("V-SA", -750.0, 750.0)`.

**Sign-convention note (must be documented in the module docstring and re-verified in Task 9):** AEMO's equation is written for flows oriented around the loop. Registered conventions: PEC positive NSW1→SA1 (our definition), V-SA positive VIC1→SA1, VIC1-NSW1 positive VIC1→NSW1. The implementer must derive `c1_signed`/`c2_signed` (i.e. whether the published 0.1410/0.8073 enter with + or −) from loop orientation: walking the loop NSW→SA (PEC), SA→VIC (reverse Heywood), VIC→NSW (VNI), a consistent circulation gives `PEC + c1·VNI − c2·Heywood = PST(φ)` **or** the all-positive form, depending on the source's orientation. Decide once, write the derivation in the docstring, and Task 9's real solve must confirm physical sanity (raising PST offset shifts flow from Heywood toward PEC, per the sources). This is a documented physical derivation, not a tuning knob: the magnitudes must remain exactly 0.1410/0.8073.

- [ ] **Step 1: Failing tests** covering: capability 0 at both levels → empty additions; Level 1 → interconnector only with ±capability bounds; Level 2 → loop `=` constraint with rhs = PST offset and exact coefficient magnitudes; combined limits present with correct types/rhs; Heywood override present; coefficient magnitudes are exactly 0.1410/0.8073 (sign free).
- [ ] **Step 2: Run, confirm fail. Implement. Green.**
- [ ] **Step 3: Commit** (`feat: add PEC overlay builder with loop and combined limits`).

### Task 3: Engine overlay seam

**Files:**
- Modify: `src/pec_lab/engine/interface.py`
- Modify: `src/pec_lab/engine/nempy_engine.py`
- Test: `tests/unit/test_nempy_engine.py` (additions), `tests/unit/test_engine_interface.py` (if absent, add minimal)

**Interfaces:**
- Protocol change (all existing callers pass no overlay; keep default `None`):

```python
class DispatchEngine(Protocol):
    def solve_historical(
        self, case: HistoricalCaseSource,
        additions: OverlayAdditions | None = None,
    ) -> DispatchResult: ...
```

- Engine translation, all inside `nempy_engine.py`:
  - `_apply_network(...)` gains `additions`: before `market.set_interconnectors(...)`, append one row per `OverlayInterconnector` to the definitions frame and apply `interconnector_limit_overrides` to matching rows' `min`/`max`. Read the definitions frame columns from `interconnector_inputs.get_interconnector_definitions()` at runtime (M2 verified they include `interconnector`, `link`, `from_region`, `to_region`, `min`, `max`, `generic_constraint_factor`, loss-share/factor columns). For PEC use `link == interconnector == "PEC"`, `generic_constraint_factor = 1.0`, and copy the frame's remaining column defaults from a regulated row (e.g. `V-SA`) with loss factors set to the lossless values (1.0 shares/factors as applicable). **Do not add PEC to the loss model frames** — nempy applies losses only to interconnectors present in `loss_functions`; absence = lossless. Verify this against installed `markets.set_interconnector_losses` before relying on it; if nempy requires every interconnector in the loss frames, give PEC an identically-zero loss function instead. Either way the zero-loss choice is already covered by a `ProvenanceRecord` from Task 1.
  - `_apply_generic_constraints(...)` gains `additions`: append `(set, type, rhs)` rows to `generic_rhs` before `set_generic_constraints`, and append `(set, interconnector, coefficient)` rows to the interconnector LHS frame before `link_interconnectors_to_generic_constraints`. Overlay constraint sets must not collide with historical set names — raise `ValueError` if a `set_name` already exists in `generic_rhs`.
  - `_net_interconnector_flows` must handle the PEC row (single link, factor 1.0 — flows net trivially).
  - `DispatchResult.generic_constraint_sets` will then naturally include the overlay sets (they're appended to `generic_rhs`) — downstream comparison relies on this.

- [ ] **Step 1: Failing unit tests** at the seams (duck-typed frames, no live solve), following the existing `FakeMarket` pattern in `tests/unit/test_nempy_engine.py`:

```python
def test_overlay_interconnector_appended_and_override_applied():
    frame = make_definitions_frame()          # includes V-SA row, min=-650 max=650
    out = _merge_overlay_interconnectors(frame, additions)   # new pure helper
    pec = out[out["interconnector"] == "PEC"].iloc[0]
    assert pec["min"] == -800.0 and pec["max"] == 800.0
    vsa = out[out["interconnector"] == "V-SA"].iloc[0]
    assert vsa["min"] == -750.0 and vsa["max"] == 750.0

def test_overlay_generic_constraints_appended_with_equality_type():
    rhs, lhs = _merge_overlay_constraints(generic_rhs, ic_lhs, additions)
    row = rhs[rhs["set"] == "PEC_LOOP_FLOW"].iloc[0]
    assert row["type"] == "=" and row["rhs"] == pytest.approx(73.7164)
    assert set(lhs[lhs["set"] == "PEC_LOOP_FLOW"]["interconnector"]) == {"PEC", "VIC1-NSW1", "V-SA"}

def test_overlay_set_name_collision_raises():
    with pytest.raises(ValueError): _merge_overlay_constraints(rhs_with_PEC_LOOP_FLOW, ic_lhs, additions)

def test_no_overlay_is_byte_identical_passthrough():
    # additions=None must leave frames untouched (invariant: removing the overlay restores history)
```

Implement the merges as pure module-level helpers (`_merge_overlay_interconnectors`, `_merge_overlay_constraints`) so they are unit-testable without nempy objects.
- [ ] **Step 2: Run, confirm fail. Implement helpers + thread `additions` through `solve_historical`/`_apply_network`/`_apply_generic_constraints`. Green.**
- [ ] **Step 3: Confirm no regression:** run the full engine unit file + `tests/unit tests/integration` offline suite; all previously passing tests stay green (the default-`None` path must be behaviourally identical).
- [ ] **Step 4: Commit** (`feat: add overlay additions seam to nempy engine adapter`).

### Task 4: Constraint impact classifier

**Files:**
- Create: `src/pec_lab/pec/classification.py`
- Test: `tests/unit/test_pec_classification.py`

**Interfaces:**
- Consumes: frozen `actual/constraints.parquet` (columns incl. `constraintid`, `marginalvalue`, `rhs`), `PecOverlaySpec`.
- Produces:

```python
@dataclass(frozen=True)
class ConstraintClassification:
    constraint_id: str
    classification: Literal["preserve", "recalculate", "replace"]
    monitored_element: str
    physical_purpose: str
    reason: str                      # why PEC does/doesn't change the flow distribution
    resolved: bool                   # False = formulation change needed but not done (M3: always False for non-preserve)
    provenance: ProvenanceRecord

def classify_binding_constraints(scenario_dir: Path, spec: PecOverlaySpec) -> tuple[ConstraintClassification, ...]: ...
def unresolved_material(classifications) -> tuple[ConstraintClassification, ...]: ...
```

Method (AGENTS §10 — physical purpose, not ID text): build a **curated classification table** for this interval's 15 actually-binding constraints (`marginalvalue != 0`), researched from AEMO's constraint naming conventions/NOS descriptions at implementation time. Each entry records monitored element, contingency/purpose, and the classification reasoning. Expected shape (implementer verifies, does not blindly copy): SA/VIC voltage-stability and Heywood transfer limits (`V_VS_LB_HY_50`, `V^^SML_NIL_3`) → `recalculate` (PEC changes the SA import flow distribution these limits protect), `resolved=False`; FCAS requirement sets → `preserve` (PEC does not change contingency FCAS needs at this confidence level, reason documented); genuinely PEC-unrelated network sets (e.g. Tasmanian `T::T_NIL_1`, QLD-side sets) → `preserve`. Binding constraints absent from the curated table → `recalculate`, `resolved=False`, reason "unresearched material constraint — conservative default". In Milestone 3 **no formulation is changed**; classifications only feed confidence and reporting.

- [ ] **Step 1: Failing tests:** classifier returns one record per actually-binding constraint from a synthetic constraints parquet; unknown binding set defaults to `recalculate`/unresolved; every record carries non-empty `physical_purpose`, `reason`, provenance; `unresolved_material` filters correctly; a constraint with `marginalvalue == 0` is not classified.
- [ ] **Step 2: Implement with the curated table. Green.**
- [ ] **Step 3: Sanity-check against the real fixture** (skip-if-missing test): all 15 real binding sets receive classifications, none defaulting silently — the curated table must cover all 15 by name with researched purposes; assert count of "unresearched" defaults == 0 for the flagship interval.
- [ ] **Step 4: Commit** (`feat: add PEC constraint impact classification for the flagship interval`).

### Task 5: Confidence gate

**Files:**
- Create: `src/pec_lab/pec/confidence.py`
- Test: `tests/unit/test_pec_confidence.py`

**Interfaces:**

```python
@dataclass(frozen=True)
class CounterfactualConfidence:
    level: int                              # 1 or 2
    rating: Literal["high", "medium", "low"]
    result_class: Literal["sensitivity", "indicative"]   # M3 can never produce "headline"
    headline_rrp_allowed: bool              # always False in M3
    reasons: tuple[str, ...]

def assess_confidence(spec: PecOverlaySpec,
                      classifications: tuple[ConstraintClassification, ...],
                      historical_grade: str) -> CounterfactualConfidence: ...
```

Rules (SPEC §8.6, encoded as data not prose): Level 1 → `low`/`sensitivity`. Level 2 → `medium` when all loop provenance records exist (they do, provisional) and every material approximation is documented; `result_class="indicative"` whenever `unresolved_material(...)` is non-empty (always true in M3). `headline_rrp_allowed = (level == 3 and rating in ("high","medium") and historical_grade in ("A","B"))` — structurally unreachable here since level ∈ {1,2}, and the expression documents Milestone 4's unlock condition. Reasons must name the unresolved constraints.

- [ ] **Step 1: Failing tests:** L1 → low/sensitivity/blocked; L2 with unresolved materials → medium/indicative/blocked with the constraint IDs in reasons; hypothetical L2 with zero unresolved still blocked (level < 3); historical grade C blocks even a synthetic level-3 spec (construct the expectation via the function, not by instantiating an illegal spec — pass `level` through a parametrised internal helper if needed).
- [ ] **Step 2: Implement. Green. Commit** (`feat: add counterfactual confidence gate blocking headline RRP`).

### Task 6: Comparison builder + explanation evidence

**Files:**
- Create: `src/pec_lab/pec/comparison.py`
- Test: `tests/unit/test_pec_comparison.py`

**Interfaces:**
- Consumes: historical `DispatchResult` (via `load_model_result`), counterfactual `DispatchResult`, `PecOverlaySpec`, classifications, `CounterfactualConfidence`, frozen `historical/*.parquet` bid tables (for bid-stack context, reusing the join conventions from `validation/comparison.py` — including the DUID/BIDTYPE direction-aware join and BDU netting).
- Produces:

```python
@dataclass(frozen=True)
class PecComparison:
    regional: pd.DataFrame          # region, historical_rrp, counterfactual_rrp, delta
    interconnectors: pd.DataFrame   # id, historical_flow, counterfactual_flow, limit_min, limit_max, utilisation_pct, headroom_mw
    dispatch_deltas: pd.DataFrame   # unit, historical_mw, counterfactual_mw, delta_mw (netted per BDU convention)
    bid_stack: pd.DataFrame         # region-level: displaced high bands / newly required bands
    constraint_changes: pd.DataFrame  # set, was_binding, now_binding, classification, resolved
    explanation_evidence: dict      # SPEC §9.6 structured facts
    confidence: CounterfactualConfidence

def build_comparison(historical, counterfactual, spec, classifications,
                     confidence, scenario_dir) -> PecComparison: ...
```

- `interconnectors` covers PEC (absent historically → historical_flow 0.0 with an `existed_historically=False` flag column), VNI, Heywood, Murraylink, Basslink, QNI/Terranora — whole-NEM (SPEC §9.2). Limits come from spec (PEC, Heywood uplift) and historical definitions.
- `constraint_changes`: binding determination for both sides reuses the slack logic conventions from `validation/comparison.py` on the model-side generic sets (which include the overlay sets from Task 3); overlay sets are labelled `origin="overlay"`.
- `explanation_evidence` (plain JSON-able dict, separately testable per AGENTS §15): PEC/VNI/Heywood flow changes, top-10 DUID deltas, binding-before/after lists, price deltas, marginal band shift per region (reuse `analyse_marginal_mechanism` inputs where practical), confidence limitations (verbatim from `confidence.reasons`).
- **Gating:** the dataclass never carries a "headline" field. Serialisation (Task 7) writes `result_class` and confidence into `comparison.json`; when `headline_rrp_allowed` is false there is **no** top-level headline key at all — counterfactual prices exist only inside the labelled evidence tables.

- [ ] **Step 1: Failing tests** with two small synthetic `DispatchResult`s: regional deltas computed; PEC row flagged not-historical; utilisation/headroom arithmetic; constraint change table marks a set that stops binding and an overlay set that binds; explanation evidence contains the six SPEC §9.6 fact families; no attribute or dict key matches `headline*` when blocked.
- [ ] **Step 2: Implement. Green. Commit** (`feat: add PEC comparison builder with structured explanation evidence`).

### Task 7: Counterfactual runner + CLI

**Files:**
- Create: `src/pec_lab/pec/runner.py`, `src/pec_lab/cli/pec_compare.py`
- Modify: `src/pec_lab/historical/scenario_builder.py` (add `"pec"` to `_GENERATED_OUTPUT_DIRS`)
- Test: `tests/unit/test_pec_runner.py`, `tests/integration/test_pec_compare_cli.py`, `tests/unit/test_scenario_builder.py` (one addition)

**Interfaces:**

```python
# pec/runner.py
@dataclass(frozen=True)
class PecRunConfig:
    scenario_dir: Path
    level: int
    capability_mw: float = 800.0
    pst_preset: str = "0deg"
    sweep_mw: tuple[float, ...] = ()          # optional capability sweep points
    raw_root: Path = Path("data/raw")
    cache_root: Path = Path("data/cache")

def run_pec_comparison(config: PecRunConfig, *, engine: DispatchEngine | None = None) -> Path: ...
```

Behaviour:
1. `assert_clean_generation_inputs()` first (module attribute, monkeypatch-friendly — mirror `reconstruct_historical`).
2. Require `scenario_dir/model/solve_metadata.json` (historical solved first); error message says to run `pec_lab.cli.reconstruct`. Load historical result via `load_model_result`.
3. Reuse the DB verification path exactly as `reconstruct_historical` does (`verify_solver_database_reuse` + `_assert_zips_match_frozen_manifest` — import them; refactor the shared block into a small helper in `reconstruction.py` if duplication exceeds ~15 lines).
4. Build spec via `stage2_overlay_spec(level, capability_mw, pst_preset)`, additions via `build_overlay`, solve `engine.solve_historical(case, additions)`.
5. For each sweep point (if any): rebuild additions at that capability, solve, record per-point regional prices + PEC/VNI/Heywood flows → one long-format frame.
6. Classifications (Task 4), confidence (Task 5, historical grade read from `scenario_dir/validation/report.json`), comparison (Task 6).
7. Write under `scenario_dir/pec/`: `comparison.json` (grade/confidence/result_class/reasons/metrics + all tables records-orient + explanation evidence, using the `_jsonable` sanitisation pattern from `validation/report.py`), the five parquet frames, `sweep.parquet` (when swept), and `run_metadata.json` (interval, level, capability, pst_preset, solver, nempy version, `generation_code_commit()`, source zip hashes, db reuse verification, solve seconds per solve, full provenance records serialised).
- CLI `python -m pec_lab.cli.pec_compare --scenario <dir> --level 2 --capability 800 --pst 0deg [--sweep 0,200,400,600,800]` mirroring `reconstruct.py` (dirty-input rejection, prints output dir + `run_metadata.json`).

- [ ] **Step 1: Failing unit tests** with a fake engine returning canned `DispatchResult`s: outputs written; frozen files byte-identical before/after (sha256 snapshot, same pattern as `test_reconstruction.py`); missing `model/` → actionable error; sweep produces one row-group per point; dirty-inputs rejection (monkeypatched) writes nothing.
- [ ] **Step 2: Scenario-builder test:** freeze re-run tolerates a `pec/` directory (extend the existing `test_frozen_rerun_tolerates_model_and_validation_outputs` pattern).
- [ ] **Step 3: Implement. Green.**
- [ ] **Step 4: CLI integration test** mirroring `test_reconstruct_cli.py` (parametrised dirty-state rejection + offline happy path with monkeypatched engine + runner).
- [ ] **Step 5: Commit** (`feat: add PEC comparison runner and pec-compare CLI`).

### Task 8: Self-contained HTML comparison report

**Files:**
- Create: `src/pec_lab/pec/report.py`
- Modify: `src/pec_lab/pec/runner.py` (call the writer at the end)
- Test: `tests/unit/test_pec_report.py`

**Interfaces:**
- Consumes: `PecComparison`, sweep frame, `run_metadata` dict.
- Produces: `write_pec_report(comparison, sweep, run_metadata, scenario_dir) -> Path` writing `scenario_dir/pec/report.html`, following `validation/report.py` conventions exactly (Agg backend, base64 PNG data URIs, no `<script`, no external URLs, fail-closed provenance footer).

Content: confidence banner (level, rating, `result_class`, unresolved constraint list) — **wording keyed to `result_class`**: "PEC transfer sensitivity (Level 1) — no counterfactual price claim" vs "Loop-aware indicative comparison (Level 2) — not a headline counterfactual result"; historical-vs-counterfactual regional price bars labelled per result_class; PEC/VNI/Heywood flow table with direction arrows (text ←/→ derived from flow sign), limits, utilisation, headroom; capability sweep line chart (x = capability MW, y = regional RRP, one line per NSW1/VIC1/SA1) when sweep data exists; top DUID deltas table; constraint changes table with classification + resolved flags; provenance appendix rendering every `ProvenanceRecord`.

- [ ] **Step 1: Failing test:** synthetic comparison → HTML contains the Level-2 indicative wording, at least 2 base64 figures (bars + sweep), zero `<script`, no `http(s)://` asset loads, the string "not a headline counterfactual result", every provenance source_document string, and — when `headline_rrp_allowed` is false — no occurrence of the phrase "headline RRP: " outside the negation sentence (assert exact template strings you implement).
- [ ] **Step 2: Implement with pure figure functions (comparison → Figure). Green.**
- [ ] **Step 3: Commit** (`feat: add self-contained PEC comparison report`).

### Task 9: Real Level 1/2 runs + counterfactual invariant regression tests

**Files:**
- Create: `tests/regression/test_pec_counterfactual_2024_07_28.py`
- Create: `scenarios/2024-07-28-sa-scarcity/2010/pec/*` (generated; commit `comparison.json`, `run_metadata.json`, `sweep.parquet`, `report.html`, small parquets — never `mms.db`)
- Modify: `README.md` (pec-compare run instructions), `.superpowers/sdd/<m3-ledger>/progress.md`

Guarded by the existing skip-if-missing local-data pattern (9 MMSDM zips + 20:10 `.loaded` file), marker per existing convention.

- [ ] **Step 1: Invariant regressions first (written before the real runs, red against stubs where possible):**

```python
@requires_local_data
def test_zero_capability_reproduces_historical_at_both_levels():
    # for level in (1, 2): solve with capability 0; compare against frozen
    # model/energy_prices.parquet and interconnector_flows.parquet:
    # prices within $0.01, flows within 0.1 MW; PEC absent from result.

@requires_local_data
def test_level1_800mw_respects_limits_and_direction_is_output():
    # |PEC flow| <= 800; PEC present in result flows; no config value equals the solved flow;
    # regional energy balance residual < 1 MW (reuse compute_energy_balance conventions).

@requires_local_data
def test_level2_loop_equality_holds_in_solution():
    # PEC + c1_signed*VNI + c2_signed*Heywood == PST offset within 0.1 MW,
    # evaluated from the solved flows with the Task 2 sign convention.

@requires_local_data
def test_headline_rrp_structurally_blocked():
    # comparison.json has result_class in {"sensitivity","indicative"} and no "headline" key.
```

Plus an offline (fake-engine) test that a **reversed** synthetic price differential produces a reversed PEC flow sign in the comparison tables (direction-can-reverse invariant §12.4 — exercised at the comparison layer offline; the real-solve direction check happens in Step 2).
- [ ] **Step 2: Run the real thing.** `pec_compare --level 1 --capability 800 --sweep 0,100,200,300,400,500,600,700,800`, then `--level 2 --capability 800` (same sweep). Wall-time budget ~15 s/solve ⇒ the 9-point sweep ≈ 2.5 min/level. Record in the task report: SA1/NSW1/VIC1 prices at each point, PEC/VNI/Heywood flows, which historical constraints stopped binding, loop-equality residual, and the **physical sanity checks**: PEC flows toward SA at 800 MW (SA1 was at $12,500), SA1 price falls monotonically-ish with capability, raising PST offset shifts flow from Heywood toward PEC. If a sanity check fails, diagnose the sign convention/mechanism — do not adjust parameters.
- [ ] **Step 3: Freeze expectations:** extend the regression file to pin the achieved Level-2 800 MW outcomes with honest tolerances (e.g. SA1 counterfactual price ± $25, PEC flow ± 5 MW, loop residual < 0.1 MW) so future changes cannot silently move the flagship counterfactual. These are frozen test expectations (AGENTS §16), not calibration.
- [ ] **Step 4: Commit artifacts + regression** (`feat: run Level 1/2 PEC sensitivities for 2024-07-28 20:10`).

### Task 10: Milestone review

- [ ] Dispatch a whole-branch review subagent (requesting-code-review pattern): acceptance vs SPEC §15 Milestone 3 bullets, scientific-integrity sweep (no fit-improving constants; overlay parameters all provenance-backed; headline gating unbypassable), cross-task integration, frozen-fixture immutability, both test suites at expected counts. Fix Important+ findings, triage minors into the ledger, force-add ledger + task reports, final commit, push.

## Self-Review Notes

- SPEC §15 M3 bullets ↔ tasks: PEC representation (T1–T3), loop/PST (T1–T3), classification framework (T4), provenance + confidence gates (T1, T5, gating enforced in T6–T8), Level 1/2 sensitivities (T9). Comparison outputs SPEC §9 → T6; §9.6 evidence object → T6; report → T8.
- AGENTS §18 invariants each have a named test in T9 (zero-capability, zero-flow-when-disabled ≡ capability-0 PEC absent, limits, reversal, balance, headline block); "removing all PEC changes restores the historical case" is T3's passthrough test + T9's zero-capability run.
- Type/name consistency verified: `OverlayAdditions` produced in T1, consumed T2→T3→T7; `PecOverlaySpec` T1→T2/T4/T5/T7; `CounterfactualConfidence` T5→T6/T8; `build_comparison` signature matches T7's call; interconnector IDs `"PEC"/"VIC1-NSW1"/"V-SA"` fixed in T2 and reused in T3/T9.
- The one deliberately deferred decision (loop coefficient signs) is bounded: magnitudes are pinned by test, the derivation is documented, and T9's physical sanity checks arbitrate — with an explicit no-tuning rule.
- No task touches Level 3 formulations, behavioural bidding, additional events, or frontend.
