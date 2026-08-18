# Task 8 Report: End-to-end reconstruction and validation of the frozen 20:10 interval

## Final grade: A (asserted from the produced evidence, not hoped for)

`scenarios/2024-07-28-sa-scarcity/2010/validation/report.json` (provenance commit `d08f30c`, nempy 3.0.3, CBC, `db_reuse_verification: verified`):

- dispatch passed: MAE 0.0003 MW (limit 5.0), material units within tolerance 100.0% (min 95%)
- interconnector flows passed: max delta 0.015 MW (limit 10.0)
- binding-constraint set agreed: Jaccard 1.00 (min 0.9); **3 of 15 actual binding sets evaluable, 12 excluded** (honest coverage disclosure, see gaps)
- price-setting mechanism matches actual marginal band in NSW1/SA1/VIC1
- SA1 price delta $0.00 (0.00%); Grade A envelope $125.00
- energy-balance max residual 0.05 MW (after the transmission-loss fix below)

## Headline comparison numbers

Regional prices ($/MWh):

| Region | Actual RRP | Model price | Delta |
|---|---|---|---|
| NSW1 | 299.99 | 299.990000 | 0.000000 |
| QLD1 | 318.37044 | 318.370445 | +0.000005 |
| SA1 | 12500.44 | 12500.440000 | 0.000000 |
| TAS1 | 309.37993 | 309.594938 | +0.215008 |
| VIC1 | 299.50 | 299.500000 | 0.000000 |

Marginal mechanism (both sides resolve to the same dispatched band price): NSW1 299.99, SA1 12500.44 (PPCCGT band 9, dispatched 380.27 MW), VIC1 299.50. `same_mechanism_all = 1.0`. The Task 6 review's feared loss-factor false negative did **not** materialise on this interval — the SA1 price sits exactly on a dispatched band price — so the check needed no widening or loss-factor surgery (per the brief: only improve the check when it misgrades a correct mechanism).

Interconnector flows (MW, AEMO MWFLOW convention):

| Interconnector | Actual | Model | Delta |
|---|---|---|---|
| N-Q-MNSP1 | 0.000 | 0.000 | 0.000 |
| NSW1-QLD1 | -35.034 | -35.020 | +0.0148 |
| T-V-MNSP1 | -215.208 | -215.210 | -0.0015 |
| V-S-MNSP1 | +169.519 | +169.519 | +0.000001 |
| V-SA | +42.516 | +42.516 | ~0 |
| VIC1-NSW1 | +50.000 | +50.000 | 0.000 |

Top DUID dispatch deltas (all 500 compared DUIDs within tolerance): MURRAY +0.098 MW, TUMUT3 +0.037 MW, PPCCGT +0.0004 MW, REECE1/GORDON/URANQ14 ~4e-6 MW; everything else at machine precision. Portfolio MAE 0.00027 MW.

Binding constraints: Jaccard 1.0 over the 3 evaluable actually-binding sets (energy-only unit/interconnector LHS recomputation); 12 of 15 actually-binding sets are excluded because their LHS carries regional FCAS terms or non-energy trader services the DispatchResult cannot re-evaluate. Disclosed in the grade reasons and pinned in the regression test — this is coverage honesty, not silent confidence.

## Discrepancies diagnosed (every one, with mechanism)

1. **MNSP two-link representation broke validation and misrepresented Basslink (FIXED, engine adapter).** nempy's `get_interconnector_flows()` returns MNSP interconnectors one row per link (T-V-MNSP1 as BLNKTAS 0.0 MW and BLNKVIC +215.21 MW), a solver-internal representation. This crashed `compare_binding_constraints` (non-unique index) and, uncorrected, would have compared +215.2 model against -215.2 actual MWFLOW. Mechanism: nempy's link definitions carry `generic_constraint_factor` = AEMO `MNSP_INTERCONNECTOR.LHSFACTOR` (BLNKTAS, TAS1→VIC1, +1; BLNKVIC, VIC1→TAS1, -1) — the exact factor NEMDE uses to evaluate interconnector terms of generic constraints. `_net_interconnector_flows` in `nempy_engine.py` now nets link flows by that factor into one AEMO-convention row per interconnector, keeping netted flows consistent with the frozen constraint LHS coefficient tables. Physical check: Basslink flowed VIC→TAS (~215 MW into higher-priced TAS1 at 309 vs VIC1 299), matching the actual -215.208.
2. **`compare_dispatch` gross-summed bidirectional units (FIXED, validation).** The engine emits generator and load energy rows per BDU; summing both sides would overstate a charging BDU against its net, generation-positive TOTALCLEARED. Fixed by `_energy_dispatch_totalcleared_convention`: generator-only → generation MW, load-only → consumption MW positive (recorded fixture fact GANNBL1: model 25.0 = actual +25.0), both sides → net generator - load (same convention already verified for BDOF constraint terms). For this interval all 8 BDUs (BALB1, BHB1, DALNTH1, DPNTB1, GANNB1, RIVNB2, TIB1, WANDB1) cleared 0/0 MW, so no metric moved — the fix protects correctness of future intervals, not this grade.
3. **VIC1 energy-balance residual 3.19 MW (FIXED, validation check).** Diagnosed exactly: for every region `dispatch + inflow - interconnector_losses = demand` to machine precision except VIC1, where the gap 3.185 MW = BLNKVIC link flow × (1 - 0.9852 from-region transmission loss factor). nempy books that MNSP TLF adjustment in `region_summary.transmission_losses` (VIC1 -3.233, sending-end base), a column `compute_energy_balance` read but never used — an oversight in the Task 6 check, not a model defect. Netting it reconciles VIC1 to +0.048 MW (0.0007% of VIC demand); the 0.048 remainder is the base difference between nempy's sending-end TLF accounting and the link-flow base. Engine-provided loss accounting, not threshold tuning.
4. **TAS1 price delta +$0.215 (ACCEPTED with mechanism explanation).** TAS1 is outside the graded mechanism regions; the 0.07% delta is consistent with nempy's documented Basslink approximations (FROMREGIONLOSSSHARE forced to 1.0 because the AEMO source does not define it properly; link TLFs 0.9777/0.9852 scaling the TAS-side marginal energy value). Largest regional price error on the interval; well inside any envelope.
5. **QLD1 delta +$0.000005** — solver arithmetic noise, no action.
6. **Binding coverage 3/15** — structural limitation of recomputing binding state from `DispatchResult` (constraint *inputs* only, no duals): sets with regional FCAS/region-LHS/non-energy services are not evaluable. Reported, not hidden; Milestone 2.1 gap below.

## What did NOT need fixing

- Marginal-mechanism check (loss factors / DUID→region map): correct on this interval, left untouched per the brief's "improve only if it misgrades" rule.
- No thresholds, bids, limits, source data, or expected values were touched anywhere.

## Pipeline wiring (Step 1)

Added `pec_lab/cli/validate.py` (mirrors the reconstruct CLI pattern: `--scenario`, clean-generation-inputs guard, thin orchestration) plus `load_model_result(model_dir)` in `historical/reconstruction.py` so validation re-runs without re-solving. TDD throughout (all new tests failed first for the expected reasons).

## Solver database note

The brief expected a one-off ~77 s rebuild (`rebuilt:sidecar_missing`). In fact `data/cache/solver/2024-07-28/mms.db` **and its sidecar** were regenerated at 13:56 today (by the Task 5 fix-round verification), so both official runs verified and reused it: `db_reuse_verification: "verified"`, with all nine source-zip hashes matching the sidecar and the frozen `source_manifest.json` cross-check passing.

## Wall times (this machine)

- Reconstruct CLI (verified DB reuse + whole-NEM solve + write): 22.5 s total, solve 14.7 s (first run) / 13.3 s (final run).
- Validate CLI (load + compare + grade + render report.json/html): 6.6 s.
- Full-pipeline regression test (tmp-copy scenario, DB reuse, solve, validate): 17.6 s.
- Echo-identity regression test: 2.3 s.
- Offline suite (tests/unit + tests/integration): 131.7 s.
- No DB rebuild was triggered at any point (see note above).

## Test results (exact)

- Offline suite `tests/unit tests/integration`: **167 passed, 1 skipped** (baseline 157 + 10 new; the skip is the pre-existing env-gated live-AEMO smoke test).
- `tests/regression/test_historical_solve_2024_07_28.py`: **3 passed** (echo identity; whole-NEM solve structure ~91 s incl. its own tmp DB build; full-pipeline Grade A freeze).
- New tests: engine netting 3 (2 pure + 1 assemble), compare_dispatch netting 2, energy balance TLF 1, load_model_result 2, validate CLI 2, echo identity 1, full-pipeline grade freeze 1.

## Regression expectations frozen

`test_full_pipeline_validates_flagship_interval_at_grade_a` asserts grade == "A" plus bounds tighter than the SPEC envelopes, at the achieved levels: SA1 delta < $1 (achieved 0), max price delta < $5 (achieved 0.22), DUID MAE < 0.5 MW (achieved 0.0003), within-tolerance ≥ 99.5% (achieved 100), max IC delta < 1 MW (achieved 0.015), Jaccard ≥ 0.99 (achieved 1.0), binding coverage exactly 3 of 15 evaluable, same mechanism. `test_echoed_actuals_validate_at_grade_a_with_perfect_metrics` pins the identity property offline (actuals echoed back grade A with perfect metrics).

## Commits

- `e1ec7d2` feat: add validation CLI and AEMO-convention interconnector netting
- `d08f30c` fix: net MNSP transmission-loss accounting in the energy balance check
- final commit: feat: reconstruct and validate 2024-07-28 20:10 historical dispatch (artifacts: `model/*.parquet` 37 KB total, `solve_metadata.json`, `validation/report.json`, `validation/report.html`; regression tests; README Milestone 2 section; this report). Nothing under `data/` committed; frozen fixture files byte-identical.

## Open gaps for Milestone 2.1

1. **Binding-constraint coverage (12 of 15 actual binding sets not evaluable).** Needs engine-side constraint results (binding state/marginal values from nempy's solver, or FCAS-aware LHS recomputation) surfaced through `DispatchResult` for a like-for-like binding comparison instead of the energy-only recomputation.
2. **Marginal-mechanism check remains NEM-wide and loss-factor-blind.** Correct on this interval, but a per-region price-setting-chain check (DUID→region map + transmission loss factors from the engine's `unit_info`) is required before trusting it on intervals where the marginal unit's loss-factor-scaled band price drifts outside ±$1 (likely at high RRP).
3. **Residual 0.048 MW VIC1 balance wedge** — reconcile nempy's sending-end TLF accounting base with the link-flow base if exact-to-machine balance is wanted.
4. **TAS1 price fidelity** (+$0.215) tied to nempy's Basslink loss-share workaround; revisit only if TAS-focused analysis is ever in scope.
5. **FCAS prices are produced but unvalidated** — no FCAS comparison exists yet (SPEC lists material FCAS interactions for validation).
6. **Intervention intervals**: `_read_actual` keeps the physical run when interventions exist; this interval has none, so the price-run/physical-run split remains untested against a real intervention case.

## Blockers

None.
