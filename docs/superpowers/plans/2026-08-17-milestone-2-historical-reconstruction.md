# Milestone 2 — Historical Reconstruction Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Solve the frozen 2024-07-28 20:10 interval as a whole-NEM Nempy dispatch case, reconcile dispatch/flows/constraints/prices against the AEMO actuals frozen in the scenario fixture, and produce a graded validation report with a visual (HTML) diagnostic.

**Architecture:** Nempy 3.0.3's `historical_inputs` pipeline (XML cache + MMS sqlite) is wrapped behind a project-owned `DispatchEngine` interface in `engine/`. `historical/` orchestrates case construction from the frozen scenario; `validation/` compares the `DispatchResult` against frozen actuals, grades A/B/C/Fail per SPEC §7, and renders a self-contained HTML report. All new AEMO source data flows through the existing immutable download + manifest path.

**Tech Stack:** Python 3.11, nempy 3.0.3 (CBC via `mip`), pandas/pyarrow, matplotlib (new dep, report rendering only), pytest.

## Global Constraints

- Python `>=3.11,<3.12`; nempy pinned `>=3.0,<4` (installed: 3.0.3, CBC solver via `mip` 1.16rc0 — already in `.venv`).
- `data/raw/` is immutable; every new AEMO source file goes through `download_immutable` + `SourceArtifact` manifest metadata. Never use nempy's own NEMWeb downloaders for MMS tables.
- No price-fitting shortcuts: no calibration constants, no bid/limit edits to match RRP (AGENTS.md §4, SPEC §7.6).
- Whole-NEM solve: all five regions `['QLD1','NSW1','VIC1','SA1','TAS1']` and all interconnectors (AGENTS.md §6).
- Nempy-specific code lives only in `engine/nempy_engine.py` + `data/mms_db.py` (DB shaped for nempy's readers) (AGENTS.md §7).
- The frozen fixture files under `scenarios/2024-07-28-sa-scarcity/2010/` written by Milestone 1 must remain byte-identical. Model/validation outputs are written to *new* subdirectories (`model/`, `validation/`) only.
- Do not mark validation as passing on RRP match alone; the report must cover dispatch, flows, constraints, marginal mechanism (AGENTS.md §5).
- No PEC overlay, no counterfactual, no dashboard/frontend (Milestone 3+).
- TDD for every task; heavy real-data tests are auto-skipped when local caches are absent, gated like the existing `real_aemo` marker pattern.
- Interval string format for all nempy calls: `'%Y/%m/%d %H:%M:%S'` (e.g. `'2024/07/28 20:10:00'`).

**Frozen inputs available (from Milestone 1):**
- `data/cache/nemde/2024-07-28/` — 288 extracted `.loaded` NEMDE files (~3.2 GB). Interval 20:10 = `NEMSPDOutputs_2024072819400.loaded`.
- `data/raw/aemo/mmsdm/2024-07/` — zips for DISPATCHPRICE, DISPATCHINTERCONNECTORRES, DISPATCHCONSTRAINT, DISPATCHLOAD, DISPATCHREGIONSUM, DUDETAILSUMMARY, INTERCONNECTOR.
- `scenarios/2024-07-28-sa-scarcity/2010/` — frozen fixture: `actual/*.parquet` (prices, dispatch, interconnectors, constraints, regions), `historical/*.parquet` (bids, initial conditions, UIGF, constraint tables), `scenario.yaml`, `source_manifest.json`, `selection.json`, `diagnostics.parquet`.

**Nempy MMS tables required by `RawInputsLoader`** (verified against installed 3.0.3 source):
`DUDETAILSUMMARY`, `DISPATCHLOAD`, `MNSP_INTERCONNECTOR`, `INTERCONNECTORCONSTRAINT`, `INTERCONNECTOR`, `DISPATCHREGIONSUM`, `LOSSMODEL`, `LOSSFACTORMODEL`. Missing raw zips: `MNSP_INTERCONNECTOR`, `INTERCONNECTORCONSTRAINT`, `LOSSMODEL`, `LOSSFACTORMODEL` (July 2024 `PUBLIC_DVD_<TABLE>_202407010000.zip` family).

---

### Task 1: Catalog + record contracts for the four loss/interconnector MMS tables

**Files:**
- Modify: `src/pec_lab/data/catalog.py`
- Modify: `src/pec_lab/data/mms.py` (extend `MMS_RECORD_CONTRACTS`)
- Test: `tests/unit/test_catalog.py`, `tests/unit/test_mms.py`

**Interfaces:**
- Consumes: existing `ArchiveSpec`, `mms_monthly_archive(table, year, month)`, `MMS_RECORD_CONTRACTS`.
- Produces: `MILESTONE2_MMS_TABLES: tuple[str, ...]` = the 4 new tables; `milestone2_archive_specs(day: date) -> tuple[ArchiveSpec, ...]` returning specs for **all 11 MMS tables + NEMDE daily archive** needed by the solver path (union of M1 tables minus DISPATCHPRICE/DISPATCHINTERCONNECTORRES/DISPATCHCONSTRAINT if not solver-required — keep it: return exactly the 8 loader tables); record contracts for the new tables.

- [ ] **Step 1: Inspect real record IDs.** The MMSDM CSV `I` rows carry `(<GROUP>, <TABLE>)`. Before hardcoding contracts, peek at one data row of each new zip after Task 1 download — but contracts are needed to parse. Instead: contracts for these tables are documented in AEMO MMS Data Model as `(MARKET_CONFIG, MNSP_INTERCONNECTOR)`, `(MARKET_CONFIG, INTERCONNECTORCONSTRAINT)`, `(MARKET_CONFIG, LOSSMODEL)`, `(MARKET_CONFIG, LOSSFACTORMODEL)`. Write tests asserting these contracts exist in `MMS_RECORD_CONTRACTS`, then verify against the real zips in Task 1 Step 6 and correct if the observed group differs (this is contract discovery, not calibration).
- [ ] **Step 2: Write failing tests** in `tests/unit/test_catalog.py`:

```python
def test_milestone2_archive_specs_cover_nempy_loader_tables():
    specs = milestone2_archive_specs(date(2024, 7, 28))
    tables = {s.table for s in specs if s.source_family == "mmsdm"}
    assert tables == {
        "DUDETAILSUMMARY", "DISPATCHLOAD", "MNSP_INTERCONNECTOR",
        "INTERCONNECTORCONSTRAINT", "INTERCONNECTOR",
        "DISPATCHREGIONSUM", "LOSSMODEL", "LOSSFACTORMODEL",
    }

def test_new_tables_use_dvd_url_family_for_july_2024():
    spec = mms_monthly_archive("LOSSMODEL", 2024, 7)
    assert "PUBLIC_DVD_LOSSMODEL_202407010000.zip" in spec.url
```

(Adapt attribute names to the real `ArchiveSpec` fields — read `catalog.py` first.)
- [ ] **Step 3: Run tests, confirm they fail** (`.venv\Scripts\python.exe -m pytest tests/unit/test_catalog.py -q`).
- [ ] **Step 4: Implement** `MILESTONE2_MMS_TABLES` and `milestone2_archive_specs` in `catalog.py`; add the 4 record contracts in `mms.py`. Run tests green.
- [ ] **Step 5: Download the four real archives** through the existing immutable path (network permitted; ~small files) with a throwaway script call per table: `download_immutable(mms_monthly_archive(t, 2024, 7), raw_root=Path("data/raw"))`. Confirm files land under `data/raw/aemo/mmsdm/2024-07/`.
- [ ] **Step 6: Verify contracts against reality:** `parse_mms_zip` each new zip with its contract; assert non-empty frames and expected key columns (`INTERCONNECTORID`, `LOSSSEGMENT`/`MWBREAKPOINT` for LOSSMODEL, etc.). Fix contract group names if the real `I` rows differ. Add a `real_aemo`-style skip-if-missing integration check in `tests/integration/test_mms_db_build.py` (created properly in Task 2).
- [ ] **Step 7: Commit** (`feat: add solver-input MMS tables to catalog`).

### Task 2: Nempy-compatible MMS sqlite builder

**Files:**
- Create: `src/pec_lab/data/mms_db.py`
- Test: `tests/unit/test_mms_db.py`, `tests/integration/test_mms_db_build.py`

**Interfaces:**
- Consumes: `parse_mms_zip(path, table_name)`, nempy `mms_db.DBManager(connection)`.
- Produces: `build_solver_database(zip_paths: dict[str, Path], db_path: Path, event_day: date) -> Path`. Creates sqlite at `db_path` with nempy's 16 declared tables (via `DBManager.create_tables()`), populated from **local** zips for the 8 loader tables. Timed tables (`DISPATCHLOAD`, `DISPATCHREGIONSUM`) are filtered to `event_day` to bound size; static/effective-date tables are loaded whole. Column subset per table comes from nempy's own declared `table_columns` (read from the `DBManager` attribute, never hardcoded) so schema stays aligned with the installed nempy.

- [ ] **Step 1: Write failing unit test** using the existing small MMS fixture zips plus new tiny fixture zips for the 4 new tables (build fixtures with 2–3 synthetic rows each, same `C`/`I`/`D` structure as existing fixtures under `tests/fixtures/mms/`):

```python
def test_build_solver_database_creates_nempy_readable_tables(tmp_path):
    db_path = build_solver_database(fixture_zip_paths(), tmp_path / "mms.db", date(2024, 7, 28))
    con = sqlite3.connect(db_path)
    rows = con.execute("SELECT COUNT(*) FROM DISPATCHREGIONSUM").fetchone()[0]
    assert rows > 0
    # nempy read path works end-to-end:
    from nempy.historical_inputs import mms_db
    mgr = mms_db.DBManager(connection=sqlite3.connect(db_path))
    demand = mgr.DISPATCHREGIONSUM.get_data("2024/07/28 20:10:00")
    assert not demand.empty
```

- [ ] **Step 2: Run, confirm fail.**
- [ ] **Step 3: Implement.** Sketch:

```python
def build_solver_database(zip_paths, db_path, event_day):
    con = sqlite3.connect(db_path)
    manager = DBManager(connection=con)
    manager.create_tables()
    for table_name, zip_path in zip_paths.items():
        frame = parse_mms_zip(zip_path, table_name)
        table = getattr(manager, table_name)
        columns = [c for c in table.table_columns if c in frame.columns]
        frame = frame.loc[:, columns]
        if table_name in ("DISPATCHLOAD", "DISPATCHREGIONSUM"):
            frame = _filter_to_day(frame, event_day)   # SETTLEMENTDATE within event_day
        frame.to_sql(table_name, con=con, if_exists="append", index=False)
    con.commit()
    return db_path
```

Match nempy's stored `SETTLEMENTDATE` string format — check what `_download_to_df`/sqlite stores (`YYYY/MM/DD HH:MM:SS`); normalise our parsed datetimes to that exact text format before insert, with a unit test asserting the stored string form.
- [ ] **Step 4: Tests green; also add integration test** (`tests/integration/test_mms_db_build.py`) that builds the real DB from `data/raw/aemo/mmsdm/2024-07/` zips, skipped with `pytest.mark.skipif` when files are absent; asserts `DBManager` getters return non-empty frames for the 20:10 interval (DUDETAILSUMMARY, DISPATCHREGIONSUM, LOSSMODEL, LOSSFACTORMODEL, INTERCONNECTOR, INTERCONNECTORCONSTRAINT, MNSP_INTERCONNECTOR, DISPATCHLOAD).
- [ ] **Step 5: Commit** (`feat: build nempy-compatible solver database from immutable raw zips`).

### Task 3: `DispatchResult` domain type + `DispatchEngine` interface

**Files:**
- Create: `src/pec_lab/domain/results.py`, `src/pec_lab/engine/__init__.py`, `src/pec_lab/engine/interface.py`
- Test: `tests/unit/test_results.py`

**Interfaces:**
- Produces:

```python
# domain/results.py
@dataclass(frozen=True)
class HistoricalCaseSource:
    interval: datetime            # tz-aware NEM time
    xml_cache_dir: Path
    mms_db_path: Path
    regions: tuple[str, ...] = ("QLD1", "NSW1", "VIC1", "SA1", "TAS1")

    def interval_string(self) -> str: ...   # '%Y/%m/%d %H:%M:%S' naive NEM wall time

@dataclass(frozen=True)
class DispatchResult:
    interval: datetime
    energy_prices: pd.DataFrame          # region, price
    unit_dispatch: pd.DataFrame          # unit, service, dispatch  (nempy get_unit_dispatch)
    interconnector_flows: pd.DataFrame   # interconnector, flow (+ losses cols as nempy returns)
    region_summary: pd.DataFrame         # nempy get_region_dispatch_summary
    fcas_prices: pd.DataFrame
    generic_constraint_sets: pd.DataFrame  # set, rhs, type (inputs used)
    solver_name: str
    over_constrained_rerun: bool
```

```python
# engine/interface.py
class DispatchEngine(Protocol):
    def solve_historical(self, case: HistoricalCaseSource) -> DispatchResult: ...
```

- [ ] **Step 1: Failing tests**: `interval_string()` renders `'2024/07/28 20:10:00'` from a `+10:00` datetime; `DispatchResult` is immutable and holds the frames passed.
- [ ] **Step 2: Fail, implement, pass.** No behaviour beyond the dataclasses and formatting.
- [ ] **Step 3: Commit** (`feat: add DispatchEngine interface and DispatchResult domain type`).

### Task 4: `NempyDispatchEngine` adapter

**Files:**
- Create: `src/pec_lab/engine/nempy_engine.py`
- Test: `tests/unit/test_nempy_engine.py`, `tests/regression/test_historical_solve_2024_07_28.py`

**Interfaces:**
- Consumes: `HistoricalCaseSource`, `DispatchResult`, sqlite DB from Task 2, XML cache dir.
- Produces: `NempyDispatchEngine()` implementing `solve_historical`. All direct nempy imports for solving stay in this file.

The solve sequence (verified against nempy 3.0.3 `markets.py` and the docs example "recreation of historical dispatch"):

```python
def solve_historical(self, case):
    con = sqlite3.connect(case.mms_db_path)
    mms = mms_db.DBManager(connection=con)
    xml = xml_cache.XMLCacheManager(str(case.xml_cache_dir))
    loader = loaders.RawInputsLoader(nemde_xml_cache_manager=xml, market_management_system_database=mms)
    loader.set_interval(case.interval_string())

    unit_inputs = units.UnitData(loader)
    interconnector_inputs = interconnectors.InterconnectorData(loader)
    constraint_inputs = constraints.ConstraintData(loader)
    demand_inputs = demand.DemandData(loader)

    unit_info = unit_inputs.get_unit_info()
    market = markets.SpotMarket(market_regions=list(case.regions), unit_info=unit_info)

    volume_bids, price_bids = unit_inputs.get_processed_bids()
    market.set_unit_volume_bids(volume_bids)
    market.set_unit_price_bids(price_bids)

    violation_costs = constraint_inputs.get_constraint_violation_prices()
    market.set_unit_bid_capacity_constraints(
        unit_inputs.get_unit_bid_availability(), violation_cost=violation_costs['unit_capacity'])
    market.set_unconstrained_intermittent_generation_forecast_constraint(
        unit_inputs.get_unit_uigf_limits(), violation_cost=violation_costs['uigf'])

    fast_start_profiles = unit_inputs.get_fast_start_profiles_for_dispatch()
    market.set_unit_ramp_rate_constraints(
        unit_inputs.get_bid_ramp_rates(), unit_inputs.get_scada_ramp_rates(),
        fast_start_profiles, run_type="fast_start_first_run",
        violation_cost=violation_costs['ramp_rate'])

    unit_inputs.add_fcas_trapezium_constraints()
    market.set_fcas_max_availability(
        unit_inputs.get_fcas_max_availability(), violation_cost=violation_costs['fcas_max_avail'])
    market.set_energy_and_regulation_capacity_constraints(
        unit_inputs.get_fcas_regulation_trapeziums(), violation_cost=violation_costs['fcas_profile'])
    market.set_joint_ramping_constraints_reg(
        unit_inputs.get_scada_ramp_rates(inlude_initial_output=True),
        fast_start_profiles, run_type="fast_start_first_run",
        violation_cost=violation_costs['fcas_profile'])
    market.set_joint_capacity_constraints(
        unit_inputs.get_contingency_services(), violation_cost=violation_costs['fcas_profile'])

    market.set_interconnectors(interconnector_inputs.get_interconnector_definitions())
    loss_functions, interpolation_break_points = interconnector_inputs.get_interconnector_loss_model()
    market.set_interconnector_losses(loss_functions, interpolation_break_points)

    market.set_fcas_requirements_constraints(
        constraint_inputs.get_fcas_requirements(), violation_cost=violation_costs['fcas'])
    market.set_generic_constraints(constraint_inputs.get_rhs_and_type_excluding_regional_fcas_constraints())
    market.make_constraints_elastic('generic', violation_cost=violation_costs['voll'])
    market.link_units_to_generic_constraints(constraint_inputs.get_unit_lhs())
    market.link_interconnectors_to_generic_constraints(constraint_inputs.get_interconnector_lhs())
    market.link_regions_to_generic_constraints(constraint_inputs.get_region_lhs())

    market.set_demand_constraints(demand_inputs.get_operational_demand())
    market.set_tie_break_constraints(cost=1e-3)

    market.dispatch(allow_over_constrained_dispatch_re_run=constraint_inputs.is_over_constrained_dispatch_rerun())
    # fast-start second pass
    dispatch = market.get_unit_dispatch()
    fast_start_profiles = unit_inputs.get_fast_start_profiles_for_dispatch(unconstrained_dispatch=dispatch)
    market.set_fast_start_constraints(fast_start_profiles)
    market.set_unit_ramp_rate_constraints(..., run_type="fast_start_second_run", ...)
    market.set_joint_ramping_constraints_reg(..., run_type="fast_start_second_run", ...)
    market.dispatch(allow_over_constrained_dispatch_re_run=...)
    return DispatchResult(...)
```

**IMPORTANT implementation notes for the engineer:**
- The exact violation-cost dict keys and elastic-constraint call pattern must be taken from nempy's shipped docs example (readthedocs "recreation of historical dispatch without Basslink switchrun") — fetch it at implementation time and mirror it exactly rather than trusting the sketch above. Where the sketch and the real example differ, the real example wins; note any deviation in the task report.
- Wrap the two-pass fast-start logic exactly as the example does (only run second pass when fast-start profiles are non-empty).
- Price ceiling/floor: pass `energy_market_ceiling_price=16600.0`, `energy_market_floor_price=-1000.0`, `fcas_market_ceiling_price=1000.0` if and only if the docs example does.

- [ ] **Step 1: Unit tests first** for pure helpers you extract (e.g. result-frame assembly from a stubbed market object using `unittest.mock` duck-typed stand-ins). Do not attempt to mock the whole nempy pipeline — keep unit tests to the seams you own.
- [ ] **Step 2: Regression test (real data, skip-if-missing):** `tests/regression/test_historical_solve_2024_07_28.py`

```python
requires_local_archives = pytest.mark.skipif(
    not (XML_CACHE.exists() and RAW_MMS.exists()), reason="local AEMO archives not present")

@requires_local_archives
def test_solve_selected_interval_returns_whole_nem_result(tmp_path):
    db = build_solver_database(real_zip_paths(), tmp_path / "mms.db", date(2024, 7, 28))
    case = HistoricalCaseSource(interval=SELECTED_INTERVAL, xml_cache_dir=XML_CACHE, mms_db_path=db)
    result = NempyDispatchEngine().solve_historical(case)
    assert set(result.energy_prices["region"]) == {"QLD1","NSW1","VIC1","SA1","TAS1"}
    assert not result.unit_dispatch.empty
    assert not result.interconnector_flows.empty
```

- [ ] **Step 3: Implement adapter until regression test passes.** Expect iteration: nempy may raise on data quirks; diagnose mechanically, never patch source data.
- [ ] **Step 4: Commit** (`feat: add NempyDispatchEngine historical solve adapter`).

### Task 5: Reconstruction orchestrator + CLI

**Files:**
- Create: `src/pec_lab/historical/reconstruction.py`, `src/pec_lab/cli/reconstruct.py`
- Modify (if needed): `src/pec_lab/historical/scenario_builder.py` (freeze-compare must ignore `model/` + `validation/` subdirs)
- Test: `tests/unit/test_reconstruction.py`, `tests/unit/test_scenario_builder.py` (additions)

**Interfaces:**
- Consumes: `build_solver_database`, `NempyDispatchEngine`, scenario fixture layout.
- Produces:

```python
# historical/reconstruction.py
@dataclass(frozen=True)
class ReconstructionConfig:
    scenario_dir: Path            # scenarios/<event>/<HHMM>
    raw_root: Path = Path("data/raw")
    cache_root: Path = Path("data/cache")

def reconstruct_historical(config: ReconstructionConfig,
                           *, engine: DispatchEngine | None = None) -> Path:
    """Reads scenario.yaml for interval/day, builds (or reuses) the solver DB under
    cache_root/solver/<day>/mms.db, solves, writes model outputs under
    scenario_dir/model/ (energy_prices.parquet, unit_dispatch.parquet,
    interconnector_flows.parquet, region_summary.parquet, fcas_prices.parquet,
    solve_metadata.json). Returns the model output dir."""
```

- CLI: `python -m pec_lab.cli.reconstruct --scenario scenarios/2024-07-28-sa-scarcity/2010` with optional `--raw-root/--cache-root`. Reuses `assert_clean_generation_inputs()` before writing model outputs (same provenance rule as prepare_event).
- `solve_metadata.json` must record: interval, solver name, nempy version, project commit (via `generation_code_commit()`), mms db source zip checksums (reuse `sha256_file`), xml file name used, over-constrained-rerun flag, wall-clock solve time.

- [ ] **Step 1: Failing unit test** for `reconstruct_historical` with a fake engine (returns canned `DispatchResult`) and a temp scenario dir copied from a minimal fixture — asserts parquet outputs + metadata written, frozen files untouched (byte-compare before/after).
- [ ] **Step 2: Freeze-compatibility test:** re-running Milestone 1's `write_scenario_fixture` against a scenario dir that now contains `model/`/`validation/` must still pass byte-identity for the frozen files and not treat the new dirs as conflicts. Read `_install_frozen_tree` first; if it already only walks the *new* tree, add the regression test proving that; if it fails on extra dirs, fix it minimally.
- [ ] **Step 3: Implement, tests green.**
- [ ] **Step 4: CLI test** mirroring `test_prepare_event_cli.py` (dirty-inputs rejection + happy path with monkeypatched engine).
- [ ] **Step 5: Commit** (`feat: add historical reconstruction orchestrator and CLI`).

### Task 6: Validation comparison + grading

**Files:**
- Create: `src/pec_lab/validation/__init__.py`, `src/pec_lab/validation/comparison.py`, `src/pec_lab/validation/grading.py`
- Test: `tests/unit/test_validation_comparison.py`, `tests/unit/test_validation_grading.py`

**Interfaces:**
- Consumes: `DispatchResult`, frozen `actual/*.parquet` + `historical/*.parquet` tables.
- Produces:

```python
# validation/comparison.py
@dataclass(frozen=True)
class ValidationEvidence:
    price_comparison: pd.DataFrame        # region, actual_rrp, model_price, delta
    dispatch_comparison: pd.DataFrame     # duid, actual_mw (totalcleared), model_mw, delta, within_tolerance
    interconnector_comparison: pd.DataFrame  # id, actual_flow, model_flow, delta
    constraint_comparison: pd.DataFrame   # set, actual_binding, model_binding(±tol via marginalvalue/lhs-rhs slack), rhs
    energy_balance: pd.DataFrame          # region: generation, demand, net_import, residual
    marginal_analysis: pd.DataFrame       # region, actual_marginal_band_price_match, model_marginal_band_price_match
    metrics: dict[str, float]             # duid_mae_mw, duid_within_tolerance_pct, max_ic_delta_mw,
                                          # max_price_delta, sa_price_delta_pct, binding_set_jaccard, ...

def build_validation_evidence(result: DispatchResult, scenario_dir: Path) -> ValidationEvidence: ...
```

```python
# validation/grading.py
@dataclass(frozen=True)
class ValidationGrade:
    grade: Literal["A", "B", "C", "FAIL"]
    reasons: tuple[str, ...]

def grade_validation(evidence: ValidationEvidence) -> ValidationGrade: ...
```

Grading thresholds (SPEC §7.2/§7.5 — encode as named constants with comments, they are diagnostic thresholds, not calibration):
- DUID tolerance: |delta| ≤ max(5 MW, 2% of actual); portfolio MAE < 5 MW; materially dispatched units (actual ≥ 5 MW) reproduced ≥ 95%.
- Interconnector flows within ±10 MW.
- Binding-constraint set agreement: actual binding = `marginalvalue != 0` in `actual/constraints.parquet`; model binding = generic-constraint slack ≈ 0 computed from model dispatch/flows against `historical/constraint_*.parquet` LHS/RHS.
- Marginal mechanism: for each of NSW1/SA1/VIC1, the model regional price must correspond to a dispatched bid band price (±$1) of some unit in that price-setting chain; Grade A requires SA1 price within 1% or $50 (whichever larger) AND same mechanism; Grade B same mechanism with modest numeric drift (SA1 within 20%); Grade C dispatch broadly matches but mechanism/marginal band differs; else FAIL.
- Grade must never be computed from RRP alone: A/B additionally require dispatch + interconnector + binding-set checks to pass their thresholds.

- [ ] **Step 1: Failing unit tests** with small synthetic frames covering: perfect match → A; small price drift same mechanism → B; wrong marginal band → C; dispatch mismatch → FAIL; RRP-only match with bad dispatch must NOT grade A/B.
- [ ] **Step 2: Implement comparison then grading; tests green.**
- [ ] **Step 3: Commit** (`feat: add historical validation evidence and grading`).

### Task 7: Validation report + HTML visualisation

**Files:**
- Modify: `pyproject.toml` (add `matplotlib>=3.8,<4` — justification: render validation diagnostics; no second dataframe stack; standard scientific plotting)
- Create: `src/pec_lab/validation/report.py`
- Test: `tests/unit/test_validation_report.py`

**Interfaces:**
- Consumes: `ValidationEvidence`, `ValidationGrade`, `DispatchResult`.
- Produces: `write_validation_report(evidence, grade, result, scenario_dir) -> Path` writing under `scenario_dir/validation/`:
  - `report.json` — machine-readable: grade, reasons, metrics, per-check tables (records orient), provenance (project commit, nempy version, solve metadata reference);
  - `report.html` — **self-contained** (matplotlib figures embedded as base64 PNG, no external assets): headline grade banner; actual-vs-model regional price bar chart; DUID dispatch scatter (actual vs model, y=x line) + top-15 absolute-delta table; interconnector flow paired bars with limits; binding-constraint agreement table; energy balance table; marginal mechanism summary. This file is the Milestone 2 visualisation deliverable.

- [ ] **Step 1: Failing test:** build tiny synthetic evidence/grade, call writer, assert `report.json` keys and that `report.html` contains the grade string, at least 3 `data:image/png;base64` figures, and no `<script src=` / external URLs.
- [ ] **Step 2: Implement with matplotlib `Agg` backend.** Chart-generation functions must be pure (evidence → Figure) and individually unit-testable.
- [ ] **Step 3: Tests green; commit** (`feat: add graded validation report with embedded diagnostics`).

### Task 8: End-to-end reconstruction of the frozen 20:10 interval

**Files:**
- Modify: `tests/regression/test_historical_solve_2024_07_28.py` (extend to full pipeline + grade assertion)
- Create: `scenarios/2024-07-28-sa-scarcity/2010/model/*` + `validation/*` (generated, committed only if compact — commit `report.json`, `solve_metadata.json`, small parquets; NOT the mms.db)
- Modify: `.superpowers/sdd/2026-08-17-milestone-2-historical-reconstruction/progress.md`, `README.md` (run instructions)

- [ ] **Step 1: Run the CLI on the real frozen scenario.** Capture wall time and outputs.
- [ ] **Step 2: Reconcile.** Compare via the validation report. For every failed check, diagnose the *mechanism* (missing FCAS interaction, loss model, fast-start, constraint treatment, tie-breaking...). Fix model mechanics only; never adjust source data. Iterate solve→validate until grade stabilises. Record every discrepancy + explanation in the task report.
- [ ] **Step 3: Freeze regression expectations:** extend the regression test to assert the achieved grade (and key metrics with tolerance) so future changes cannot silently degrade the flagship interval.
- [ ] **Step 4: Honest reporting.** If the final grade is C or FAIL, that is the reported outcome — document the mechanism gap and what Milestone 2.1 would need. Do not massage.
- [ ] **Step 5: Update ledger + README; commit** (`feat: reconstruct and validate 2024-07-28 20:10 historical dispatch`).

### Task 9: Milestone review

- [ ] Dispatch a code-review subagent over the whole milestone branch (requesting-code-review pattern); fix Important+ findings; re-run full offline suite + regression test; update SDD ledger; final commit.

## Self-Review Notes

- SPEC §15 M2 bullets ↔ tasks: whole-NEM case (T2–T4), solve (T4), reconcile (T6, T8), validation report + grade (T6–T8). Visualisation (user requirement) → T7.
- All nempy imports confined to `engine/nempy_engine.py` + `data/mms_db.py` (mms_db uses only nempy's DB schema declarations — documented boundary exception, since duplicating the schema would guarantee drift).
- Frozen fixture immutability preserved: model/validation outputs live in new subdirs; T5 Step 2 proves freeze-compare compatibility.
- No task touches PEC, counterfactuals, or frontend.
