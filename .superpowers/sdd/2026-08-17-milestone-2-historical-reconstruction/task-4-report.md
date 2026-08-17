# Task 4 Report: NempyDispatchEngine adapter

## Summary

`src/pec_lab/engine/nempy_engine.py` implements `NempyDispatchEngine(solver_name="CBC")` with `solve_historical(case) -> DispatchResult`, wrapping nempy 3.0.3's historical dispatch pipeline behind the project `DispatchEngine` interface. All direct nempy solve imports live in this module only. The pipeline mirrors nempy's own "Recreating Historical Dispatch" detailed example verbatim (the copy shipped inside the installed nempy 3.0.3 distribution METADATA, identical to the readthedocs example), decomposed into private stage methods: `_apply_bids`, `_apply_unit_capacity_constraints`, `_apply_ramp_rates_first_run`, `_apply_fcas`, `_apply_network`, `_apply_generic_constraints`, `_apply_demand_and_tie_breaks`, `_apply_fast_start_second_run`, `_assemble_result`.

The frozen interval (2024-07-28 20:10 NEM time) solves end-to-end on real AEMO data: whole-NEM (all 5 regions), all interconnectors including both Basslink links, 1088 unit-dispatch rows, 50 FCAS price rows, 904 generic constraint sets. AEMO did not use the over-constrained dispatch rerun for this interval (`over_constrained_rerun=False`).

## Wall times (measured, this machine)

- `build_solver_database` from real zips: 76.7–79.2 s across runs.
- **Solve (`solve_historical`, includes XML load, preprocessing, both dispatch passes): 13.5 s.**
- Regression pytest end-to-end (DB build + solve + assertions): 90.71 s.

## Test results

- `tests/unit/test_nempy_engine.py`: **7 passed** (first confirmed failing with `ModuleNotFoundError: No module named 'pec_lab.engine.nempy_engine'` — TDD red phase verified; tests were not modified).
- `tests/regression` (`test_historical_solve_2024_07_28.py`): **1 passed** in 90.71 s (real data; skipif-guarded on the 9 local MMSDM zips **and** the 20:10 `.loaded` cache file; marked `real_aemo`, consistent with `tests/integration/test_mms_db_build.py`).
- Full offline suite `tests/unit tests/integration`: **105 passed, 1 skipped** (the skip is the pre-existing env-gated live-AEMO smoke test, `PEC_LAB_RUN_REAL_AEMO=1`).

## Real-data quirk found and mechanical resolution

**Symptom:** first real solve failed in `market.set_interconnectors` with `ColumnDataTypeError: Column from_region_loss_factor should have type <class 'numpy.float64'>`.

**Mechanism (diagnosed, not patched around):** the July 2024 MMSDM `MNSP_INTERCONNECTOR` table contains rows for decommissioned MNSP registrations (N-Q-MNSP1/Directlink 2005, V-S-MNSP1/Murraylink 2002–2003) whose `FROM_REGION_TLF`/`TO_REGION_TLF` CSV fields are **empty**. Our `parse_mms_zip` yields raw strings, so `build_solver_database` inserted `''`. SQLite's REAL type affinity converts numeric-looking text but leaves `''` as TEXT, so nempy read the column back as object dtype; the object dtype then propagated through nempy's concat into the interconnector definitions frame even though only Basslink rows survive filtering. Nempy's own downloader path uses `pd.read_csv`, which parses empty fields as NaN → sqlite NULL → float64 on read. Our data preparation therefore deviated from what nempy's downloader would have produced — exactly the case the brief authorises fixing in our db-building code.

**Fix:** one line in `build_solver_database` (`src/pec_lab/data/mms_db.py`): `frame = frame.replace({"": None})` before `to_sql`, storing empty CSV fields as NULL for all tables — semantically identical to the nempy downloader's NaN → NULL behaviour. No AEMO values were altered (empty field → NULL is a lossless canonicalisation); raw zips untouched. All 105 offline tests, including the existing `test_mms_db.py` and real-data integration DB test, still pass.

**Scope note for reviewer:** this adds `src/pec_lab/data/mms_db.py` (a Task 2 file) to the commit beyond the originally listed Task 4 files. It was required for the regression test to pass and is the correct layer per module boundaries (data canonicalisation belongs in `data/`, not the engine adapter). The file had no uncommitted changes from the concurrent task before my edit.

## Deviations from the brief's pipeline sketch (docs example wins, per the brief)

1. **No `link_regions_to_generic_constraints`.** The sketch said to link units/interconnectors/regions; the docs example links only units and interconnectors. Regional FCAS constraints are handled separately via `get_fcas_requirements()` + `set_fcas_requirements_constraints`, and the generic RHS set explicitly *excludes* regional FCAS constraints (`get_rhs_and_type_excluding_regional_fcas_constraints`), so region linkage is not part of the documented workflow. Followed the docs example.
2. **No `make_constraints_elastic` call.** The sketch mentioned making generic constraints elastic; the docs example instead passes `constraint_inputs.get_violation_costs()` directly as `violation_cost=` to both `set_fcas_requirements_constraints` and `set_generic_constraints` (which makes them elastic internally). Followed the docs example.
3. **Fast-start second pass has no intermediate re-dispatch.** Exactly as in the docs example: dispatch once unconstrained, derive fast-start profiles from that dispatch, apply `set_fast_start_constraints` + second-run ramp and joint-ramping constraints, then the single final dispatch (with over-constrained rerun args only when `is_over_constrained_dispatch_rerun()` is true, using the example's exact floor/ceiling values −1000.0 / 17500.0 / 1000.0).

## Minor implementation notes

- `_make_xml_cache_manager` sets the manager's interval and checks `interval_inputs_in_cache()` **before** any `RawInputsLoader.set_interval` call, so a missing `.loaded` file raises `FileNotFoundError` (naming interval and expected file) rather than triggering nempy's NEMWeb download path. nempy's `get_file_name()` falls back to the `_OCD.loaded` variant name when the plain file is absent; the error message normalises to the canonical name.
- `get_constraint_violation_prices()` is called once and indexed, rather than re-called per constraint family as in the example script; it is a pure read of the same XML dict, so behaviour is identical.
- `market.solver_name` is assigned unconditionally from the engine's `solver_name` (default "CBC" matches SpotMarket's default).
- The docs example's post-solve comparison against `DISPATCHPRICE.ROP` is intentionally **not** implemented — price validation is Task 6/8; the regression test asserts only structural completeness and the −1000 floor.
- Solved result for the record (measured AEMO facts vs model NOT yet validated — Task 6): energy prices NSW1 299.99, QLD1 318.37, SA1 12500.44, TAS1 309.59, VIC1 299.50 $/MWh; V-SA (Heywood) +42.5 MW, V-S-MNSP1 (Murraylink) +169.5 MW, VIC1-NSW1 +50.0 MW, NSW1-QLD1 −35.0 MW, Basslink BLNKVIC +215.2 MW. These are unvalidated model outputs, recorded here only as evidence the solve produces physically sensible whole-NEM structure.
- Known warning: nempy's `solver_interface.py` emits a pandas `FutureWarning` (groupby.apply on grouping columns) during dispatch; third-party, not actionable here.

## Things a reviewer should scrutinise

- The `replace({"": None})` canonicalisation applies to **all** tables/columns in `build_solver_database`, not just `MNSP_INTERCONNECTOR`. I judged blanket NULL-for-empty to match the nempy downloader semantics everywhere; if any downstream consumer relied on empty strings surviving (none do today), this would surface.
- `over_constrained_rerun` in `DispatchResult` records whether the rerun branch was *taken* (i.e. `is_over_constrained_dispatch_rerun()`), which for this interval is False; the field name could be read as "was allowed".
- The regression test carries the `real_aemo` marker following the existing convention in `tests/integration/test_mms_db_build.py`, although it only reads local files (the marker text says "requires live AEMO/NEMWeb access").
