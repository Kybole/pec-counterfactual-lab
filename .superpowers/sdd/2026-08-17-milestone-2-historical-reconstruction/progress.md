# Milestone 2 — Historical Reconstruction — Progress Ledger

Plan: `docs/superpowers/plans/2026-08-17-milestone-2-historical-reconstruction.md`
Branch: `milestone-2-historical-reconstruction` (from master @ a112c71)

## Tasks

- Task 1: MMS catalog + record contracts for solver tables — complete (commits 0aea3bf..32475b5, review clean after annotation fix)
- Task 2: Nempy-compatible MMS sqlite builder — complete (commits 9ac164c..6f51e79, review clean after fix round 1: intervention filter, atomic rebuild, gated nempy workaround; SOLVER_MMS_TABLES = 9 tables incl. DISPATCHINTERCONNECTORRES)
- Task 3: DispatchResult domain type + DispatchEngine interface — complete (commit 6ced4ee, review clean)
- Task 4: NempyDispatchEngine adapter — complete (commit a016c34, real 20:10 interval solves whole-NEM in ~13.5s; review clean — approve, minors deferred to final review)
- Task 5: Reconstruction orchestrator + CLI — complete (commits 0b6a8a3 + fd0c4f5; real CLI run reproduces Task 4 solve, frozen files byte-identical, freeze-compare tolerates model//validation/ dirs). Review Important fixed in fa79556 (sidecar manifest + verified reuse + frozen-manifest cross-check; 152 passed, 1 skipped incl. real-data build); minors deferred below.
- Task 6: Validation comparison + grading — complete (commit 461199f, 24 focused tests; identity check on real fixture grades A). Review Important fixed in 60c0385 (BDOF evaluated as net energy service, verified sign convention; evaluable sets 563->837/1062, binding coverage 2/15->3/15 incl. V^^SML_NIL_3; coverage disclosed in grade reasons; 152 passed, 1 skipped); minors deferred below.
- Task 7: Validation report + HTML visualisation — complete (commit 764f89f, self-contained HTML with embedded figures). Review Importants fixed in ae35b9c (fail-closed provenance, no partial artifacts; NaN/NA/NaT/inf sanitisation with distinguishable Infinity sentinels; 157 passed, 1 skipped); minors deferred below.
- Task 8: End-to-end reconstruction of frozen 20:10 interval — complete (commits e1ec7d2 + d08f30c + 0613702). GRADE A: SA1 12,500.44 delta $0.00, dispatch MAE 0.0003 MW, max IC delta 0.015 MW, Jaccard 1.00 over evaluable sets (3/15 binding coverage disclosed), same mechanism NSW1/SA1/VIC1 (PPCCGT band 9 sets SA1). Mechanism fixes: MNSP two-link netting via LHSFACTOR; BDU dispatch netting; Basslink TLF netting in energy balance. TAS1 +$0.215 accepted (nempy Basslink loss approximations). Offline suite 167 passed 1 skipped; regression 3 passed incl. Grade-A freeze. Milestone 2.1 gaps recorded in task-8-report.md.
- Task 9: Milestone review — complete. Verdict: approve. Suites re-run by reviewer: offline 167 passed 1 skipped; regression 3 passed. Acceptance checklist all pass; scientific-integrity sweep clean (all three Task 8 mechanism fixes verified as documented conventions, none touch the solve); provenance chain closed (`git diff d08f30c..HEAD -- src/` empty, artifacts reproducible from committed code); frozen fixtures byte-identical; no raw data committed. One Important (this ledger + task 1-3 reports not committed — fixed in the closing docs commit) plus scratch-file sweep.

## Milestone 2 final review triage (carried to Milestone 3)

Loud notes (scientific relevance, must address before trusting future intervals):
- Marginal-mechanism check is NEM-wide and loss-factor-blind. This interval's Grade A does not lean on it (exact price/dispatch/flow corroboration; SA1 sits exactly on PPCCGT band 9), but it MUST be reworked (DUID->region map + loss factors) before any future high-RRP interval's grade is trusted. (Milestone 2.1 gap #2)
- `_read_actual` keeps max-intervention rows including prices; wrong under AEMO intervention pricing. Provably harmless here (intervention=0 pinned). Rework before validating any intervened interval. (Milestone 2.1 gap #6)
- Grade C remains reachable with a failed binding gate — an explicit SPEC §7.5 interpretation decision is required in Milestone 3, not an implicit code choice.

Carried minors (no integrity impact this interval): marginal-band walk gross-sums BDUs; sqlite3.connect creates empty file on missing DB path; non-atomic model/ rewrite on rerun; violated-constraint flag absent (negative slack classified binding, absorbable by degenerate flag); xml_cache_file records name not checksum; energy-balance residual gates no grade; `_TABLE_NAMES` hardcodes evidence frames; `real_aemo` marker mislabel; `over_constrained_rerun`/dispatch_type docstring gaps; `_OCD.loaded` duplication; CWD-relative regression paths; `<script` assertion strength; `.loc[order]` self-defence; inner-join set drops; untested threshold boundaries.

Resolved/superseded from earlier backlog: committed echo-identity regression test (Task 8); `compare_dispatch` BDU netting (Task 8); `project_commit: None` footer (fail-closed fix); `_GENERATED_OUTPUT_DIRS` documentation.

## Minor findings for final review

Task 4 review (approve; Minor/Nit only):
- `nempy_engine.py` `_make_xml_cache_manager`: XMLCacheManager `__init__` mkdirs the cache dir as a side effect; an explicit `cache_dir.is_dir()` pre-check would avoid the write side effect and give the curated error when the parent is missing too.
- `nempy_engine.py` solve: `sqlite3.connect` on a missing `mms_db_path` silently creates an empty file and fails deep in DBManager; symmetrical existence check would be cheap.
- `tests/regression/test_historical_solve_2024_07_28.py`: `real_aemo` marker semantics don't fit (no network used); consider a distinct `local_real_data` marker (existing convention in test_mms_db_build.py has the same mislabel).
- `domain/results.py` `over_constrained_rerun`: field records whether the rerun was taken, not permitted — add a clarifying comment.
- Regression test path constants are CWD-relative at import time; skip guard silently skips outside repo root (matches existing convention).

Task 6 review (Important fixed in fix round; remaining Minor/Nit, several targeted at Task 8):
- Marginal mechanism check is weak both directions: NEM-wide candidates without loss factors at +-$1 can false-positive at common price points ($0/$300) and false-negative on a correct mechanism at high prices (loss-factor scaling exceeds $1 at $12,500). Expected to bite the first real solve (Task 8) — needs DUID->region map + loss factors, likely via engine-exposed unit_info.
- Violated constraints (negative slack) are classified as binding and can be swallowed by the degenerate flag; a separate `violated` flag would keep evidence honest.
- Grade C reachable with a failed binding gate — deliberate decision needed vs SPEC §7.5 FAIL wording.
- Energy-balance residual never gates any grade; a generous sanity bound blocking A/B would cost nothing.
- `_read_actual` keeps max-intervention rows for all tables including prices; wrong under AEMO intervention pricing (harmless in this fixture, intervention=0 throughout).
- No committed end-to-end fixture->evidence->grade test; echo-identity check lives only in throwaway scripts — Task 8 should pin it in the regression suite.
- (from BDOF fix round) `compare_dispatch` and the marginal-band walk sum energy dispatch by unit without netting `dispatch_type`; could overstate model_mw for a bidirectional unit dispatched on both sides simultaneously — check during Task 8 reconciliation.
- Nits: inner-join on constraint rhs/type can silently drop sets; threshold boundary values untested; max_price_delta NaN-skips one-sided regions.

Task 5 review (Important -> fix round `fix: verify solver database provenance before reuse`; remaining Minor/Nit):
- model/ rewrite is non-atomic on rerun (parquets in place, metadata last); suggest stage-and-swap or delete metadata first.
- xml_cache_file records a name, not a checksum; record sha256 of the .loaded file in a follow-up.
- `_GENERATED_OUTPUT_DIRS` filter matches by top-level name alone; comment warning that frozen content must never use `model`/`validation` names.
- Misleading FileExistsError message when target has only generated dirs; missing validation/-alongside-conflict test variant.
- `_OCD.loaded` normalisation duplicated in two engine functions.

Task 7 review (2 Important -> fix round `fix: fail closed on report provenance and sanitise non-finite values`; remaining Minor/Nit):
- `_TABLE_NAMES` hardcodes the six evidence frames; a new ValidationEvidence DataFrame field would silently vanish from report.json — iterate dataclass fields for the JSON side.
- Provenance footer renders `project_commit: None` as literal text; missing commit deserves visual weight (superseded if fail-closed fix removes the None case).
- Nits: assert `<script` (not just `<script src=`) in self-containment test; `matplotlib.use("Agg")` is a package-wide import side effect via validation/__init__; `_top_dispatch_deltas` `.loc[order]` would duplicate on non-unique index.
