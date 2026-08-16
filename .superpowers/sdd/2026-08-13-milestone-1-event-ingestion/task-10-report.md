# Task 10 Report: 28 July 2024 Acceptance Workflow

## Status

DONE. Implementation, acceptance, and required review are complete on
`milestone-1-event-ingestion`. The first Task 10 review found two Important
provenance defects; re-review confirmed those fixes and found one remaining
post-root Git failure path. After that fix, final re-review reported no
Critical, Important, or Minor issues and assessed Task 10 ready to merge. The
real AEMO-backed workflow selected and froze one compact 20:10 NEM-time
fixture. No Milestone 2 dispatch reconstruction, historical validation grade,
Nempy solve, PEC counterfactual, or UI work was performed.

## Defect, RED, and GREEN evidence

Real NEMDE interval data exposed a direction-contract mismatch:
`get_unit_volume_bids()` supplied null `DIRECTION` for most rows while the
corresponding price bids supplied `GENERATOR` or `LOAD`. The previous
independent `.eq("GENERATOR")` volume filter therefore discarded conventional
generator volume bids and reduced the documented SA high-price bid-exposure
selector feature to zero.

A single regression test was added for a generator price bid with a null
volume direction alongside a load-only DUID with the same null volume-side
direction. It requires the generator volume row to survive and the load-only
row to remain excluded.

RED:

    .\.venv\Scripts\python.exe -m pytest tests/unit/test_diagnostics.py::test_energy_bid_rows_matches_null_direction_volume_to_generator_price_duid -v

Result: `1 failed`. The expected assertion showed an empty selected volume
DUID list instead of `["SAGEN1"]`.

Minimum fix: retain explicit generator volume rows, and admit a null-direction
volume row only when its DUID appears in the already filtered generator energy
price rows. Missing volume-direction columns are likewise constrained by the
generator price-side DUID contract. Null rows are not broadly reclassified as
generators.

GREEN:

    .\.venv\Scripts\python.exe -m pytest tests/unit/test_diagnostics.py::test_energy_bid_rows_matches_null_direction_volume_to_generator_price_duid -v

Result: `1 passed`.

Focused diagnostics module:

    .\.venv\Scripts\python.exe -m pytest tests/unit/test_diagnostics.py -v

Result: `5 passed`.

## Live MMSDM contract defect

The real July MMSDM archives also showed that the synthetic parser assumptions
did not match the live record contracts. The parser previously matched only a
single table token; the live files distinguish record class and record type,
including `DISPATCH/UNIT_SOLUTION`,
`PARTICIPANT_REGISTRATION/DUDETAILSUMMARY`, and
`MARKET_CONFIG/INTERCONNECTOR`. Live interconnector definitions also use
`REGIONFROM` and `REGIONTO`.

Commit `4969b5d` added explicit class/type contracts for all seven required
MMSDM tables, normalized the interconnector region columns, updated the seven
small MMS fixtures, and added parameterized acceptance and wrong-section
regressions in `tests/unit/test_mms.py`. This adapter correction was required
before the real event could be parsed; it did not alter source archives.

## Provenance reproducibility defect and fix

Review found that the original manifest used invocation `HEAD` as
`project_commit`. After committing the fixture, an otherwise identical cached
rerun therefore generated a different manifest and failed the strict frozen
tree comparison. The original fixture also named parent commit `4969b5d`,
although commit `dcea0e1` contained the diagnostics fix used to generate it.

The approved contract now defines `project_commit` as the latest commit that
changed the declared generation inputs: `pyproject.toml` or `src/pec_lab`.
Report/data-only commits no longer perturb frozen bytes, while a change to
generation code advances the recorded commit. The real CLI also rejects
staged, unstaged, or non-ignored untracked changes under those generation
inputs before preparation begins. Git-unavailable environments retain the
existing nullable `project_commit` behavior.

Regression coverage proves:

- a report-only commit leaves the generation commit stable;
- a generation-code commit changes it;
- strict existing-tree comparison remains byte-identical after a report-only
  commit;
- staged, unstaged, and untracked generation inputs are rejected before
  preparation starts;
- nested working directories, including repository paths containing spaces,
  resolve to the repository root before top-anchored pathspecs are evaluated;
- a present but unusable Git repository fails closed rather than silently
  bypassing provenance;
- unrelated untracked report evidence is ignored.

Focused GREEN after restart:

    .\.venv\Scripts\python.exe -m pytest tests\unit\test_manifest.py tests\unit\test_prepare_event_cli.py -v

Result after the first provenance correction: `10 passed` in 13.08 seconds.

The required Task 10 review then found that cwd-relative pathspecs could still
bypass those checks below the repository root, and that the manifest omitted
the Nempy version required by `SPEC.md` and `AGENTS.md`. TDD added four failing
regressions for Nempy metadata, nested paths, spaces in repository paths, dirty
nested inputs, and non-repository failure. All four failed for the expected
missing behavior before commit `c33803c` resolved the Git top level, used
top-anchored pathspecs, failed closed on Git errors, and recorded installed
Nempy `3.0.3`.

Focused GREEN:

    .\.venv\Scripts\python.exe -m pytest tests\unit\test_manifest.py -v

Result: `11 passed` in 10.87 seconds. The broader manifest, CLI, and scenario
fixture group was `19 passed` in 17.80 seconds.

Re-review found that Git becoming unavailable after a successful root probe
could still yield nullable provenance or skip the dirty check. Two focused
regressions first failed because neither path raised. Commit `3a17587` now
treats only an initially missing Git executable as unavailable; other
`OSError` failures and post-root unavailability fail closed. Focused GREEN was
`13 passed` in 10.21 seconds, and the complete offline suite was
`53 passed, 1 deselected` in 18.29 seconds.

## Fixture safety and recovery comparison

The recovered `scenarios/2024-07-28-sa-scarcity/2010` fixture was preserved
while the corrected pipeline ran separately under
`data/cache/task-10-temp-scenarios/`. The unchanged mechanical acceptance
assertions passed against that temporary fixture before replacement.

Comparison evidence:

- both old and corrected fixtures selected 20:10;
- both used the same eight source filenames, byte sizes, and SHA-256 hashes;
- the recovered diagnostics reported zero
  `sa_high_price_dispatch_mw` in all 49 intervals;
- corrected diagnostics report positive exposure in 28 intervals;
- corrected 20:10 exposure is `78.26569 MW`;
- the changed compact files were `diagnostics.parquet`, `selection.json`, and
  `source_manifest.json`; the manifest difference was fresh download
  timestamps for identical immutable source bytes.

This established that the recovered zero-exposure content was obsolete. Only
that untracked recovered fixture was replaced. The final event directory
contains exactly one selected interval folder: `2010`.

## Selected interval and reason

Selected interval: `2024-07-28T20:10:00+10:00`

Selector: `v1`

Score: `0.8306122448979592`

Reason:

> 2024-07-28 20:10 selected by v1: SA RRP $12,500.44, NSW-SA spread
> $12,200.45, network pressure headroom 0.0 MW, 11 binding constraints,
> and 78.3 MW diagnostic high-price SA bid exposure.

The high-price exposure is a deterministic ranking feature only. It does not
identify the NEMDE marginal unit, reconstruct price formation, or constitute a
historical validation result.

## Source provenance

The manifest records parser version `0.1.0`, event ID
`2024-07-28-sa-scarcity`, Nempy version `3.0.3`, generation-code commit
`5620c82490e71e9200b3fab02ccb400d5ef99687`, source URLs, relative
immutable raw paths, coverage, download timestamps, sizes, and these SHA-256
hashes:

| Source artifact | Coverage | Bytes | SHA-256 |
| --- | --- | ---: | --- |
| `NemSpdOutputs_20240728_loaded.zip` | 2024-07-28 | 156110270 | `029a8435b8cfc0adb033364d88c0d5886ee1e6e2a94df63f698603c51840a6fb` |
| `PUBLIC_DVD_DISPATCHCONSTRAINT_202407010000.zip` | 2024-07-01 to 2024-07-31 | 151041086 | `ea0f375de2e1510fe31e23ce7fbffd80e9035e2c3c57ea4ec9770cf06fc9be96` |
| `PUBLIC_DVD_DISPATCHINTERCONNECTORRES_202407010000.zip` | 2024-07-01 to 2024-07-31 | 1562079 | `0c737ad3593cec5b699227de4a22f0382d901aad76530c0ca970543a98734216` |
| `PUBLIC_DVD_DISPATCHLOAD_202407010000.zip` | 2024-07-01 to 2024-07-31 | 101237013 | `064bfe51909ab23e62f2d69227efff80f55787bf491b19fee5236b94573289b2` |
| `PUBLIC_DVD_DISPATCHPRICE_202407010000.zip` | 2024-07-01 to 2024-07-31 | 1703588 | `cad08133808694dde84da237d250c7747d334cd6de1484e1cc225298bace7037` |
| `PUBLIC_DVD_DISPATCHREGIONSUM_202407010000.zip` | 2024-07-01 to 2024-07-31 | 5322891 | `09a314d4f16e36763191e753f8ecff7d48be3dd7dbd7d0bc2f9817b829433087` |
| `PUBLIC_DVD_DUDETAILSUMMARY_202407010000.zip` | 2024-07-01 to 2024-07-31 | 197525 | `9165c2a2ada2c2e3ae43e6101c8e7fafca8ab52573bfdd74e8cf300b793337ed` |
| `PUBLIC_DVD_INTERCONNECTOR_202407010000.zip` | 2024-07-01 to 2024-07-31 | 610 | `bd70c7f696fda8d8d25794bb0e12712f747668183f66716008820f939e7ac306` |

The immutable source bytes remain under ignored `data/raw/`; extracted NEMDE
files and temporary comparison outputs remain under ignored `data/cache/`.
No raw archive or cache output is included in the Task 10 commit.

After each review fix was committed, the corrected pipeline was regenerated
from the immutable cache under isolated `data/cache/` scenario roots. The
audited comparisons found the same 18-file set and all 17 non-manifest files
byte-identical. The first approved correction changed the generation-code
commit (`df08b6a` to `c33803c`) and added required
`nempy_version: 3.0.3`; all eight artifact records, event ID, and parser
version were unchanged. The final regeneration under
`data/cache/task-10-review-3a17587-scenarios/` differed only in
`project_commit` (`c33803c` to `3a17587`). Each frozen manifest was verified
byte-for-byte against its isolated regeneration.

The final Milestone 1 whole-branch review first advanced generation provenance
to `54ff657` after correcting event-window validation and completing the
deferred intervention regression. It then identified that the CLI enforced the
dirty-input guard but the public `prepare_event()` entry point did not. Commit
`5620c82` moved the same fail-closed guard to the preparation boundary and
added a direct-API regression proving source processing cannot begin when
generation inputs are dirty. An isolated regeneration after that commit had
the same 18-file set and all 17 non-manifest files byte-identical; the only
manifest change was `project_commit` (`54ff657` to `5620c82`).

## Real preparation and mechanical acceptance

Normal preparation:

    .\.venv\Scripts\python.exe -m pec_lab.cli.prepare_event --date 2024-07-28 --event-id 2024-07-28-sa-scarcity --start 17:00 --end 21:00

Result: exit 0; created
`scenarios/2024-07-28-sa-scarcity/2010`.

The unchanged task-brief acceptance assertions then printed:

    Milestone 1 acceptance PASS
    Selected interval: 2024-07-28T20:10:00+10:00
    Selection reason: 2024-07-28 20:10 selected by v1: SA RRP $12,500.44, NSW-SA spread $12,200.45, network pressure headroom 0.0 MW, 11 binding constraints, and 78.3 MW diagnostic high-price SA bid exposure.

Acceptance confirmed:

- exactly one selected interval directory;
- exactly eight approved source artifacts with non-empty sizes and 64-character
  SHA-256 hashes;
- exactly 49 inclusive five-minute diagnostics from 17:00 through 21:00;
- selector version `v1`;
- SA maximum RRP above $5,000/MWh;
- required NEMDE price-bid and constraint inputs;
- required AEMO actual price, dispatch, interconnector, and constraint outputs;
- `historical_solver_status: not_run`;
- `pec_counterfactual_status: not_run`.

## Cached reproducibility

    .\.venv\Scripts\python.exe -m pec_lab.cli.prepare_event --date 2024-07-28 --event-id 2024-07-28-sa-scarcity --start 17:00 --end 21:00 --no-download

Result: exit 0, selected 20:10 with the identical score and reason. The frozen
fixture writer's full-tree file-set and SHA-256 comparison accepted the
existing fixture; any byte difference would have raised `FileExistsError`.
The final post-review run completed in 258.97 seconds and proves byte-equivalent
compact output from the immutable cache.

## Test results

Final whole-branch offline suite:

    .\.venv\Scripts\python.exe -m pytest -m "not real_aemo" -v

Final result after the whole-branch review fix: `56 passed, 1 deselected` in
37.49 seconds.

Opt-in live AEMO smoke test:

    $env:PEC_LAB_RUN_REAL_AEMO='1'; .\.venv\Scripts\python.exe -m pytest tests/integration/test_real_aemo_catalog_smoke.py -v

Fresh result after the final code commit: `1 passed` in 11.94 seconds. The
downloaded archive name and greater-than-100-MB size assertions passed.

The unchanged mechanical acceptance assertions printed
`Milestone 1 acceptance PASS` for 20:10. Together with the successful strict
`--no-download` rerun, focused provenance tests, complete offline suite, and
live smoke test, these are the fresh post-restart verification gates.

## Required task review

The final independent review at `b92fa4d` confirmed:

- no Critical, Important, or Minor issues remain;
- initial Git absence remains compatible with nullable provenance, while other
  and post-root Git failures fail closed;
- the frozen manifest truthfully records generation commit `3a17587`, Nempy
  `3.0.3`, and eight unchanged immutable artifacts;
- the audited fixture correction changed only manifest provenance;
- raw/cache tracking, scientific language, and the Milestone 1 boundary remain
  compliant.

Assessment: `Ready to merge: Yes`.

## Final whole-branch review

The first final Milestone 1 review at `e749ae2` found no Critical issues. It
confirmed the frozen fixture and the preceding review corrections were sound,
then identified one Important boundary gap: a direct call to public
`prepare_event()` could bypass the CLI-only dirty-generation check. It also
identified stale final evidence in this report and the progress ledger.

TDD evidence for the boundary correction:

    .\.venv\Scripts\python.exe -m pytest tests\integration\test_prepare_event_pipeline.py::test_prepare_event_rejects_dirty_generation_inputs_before_processing -v

RED: `1 failed`; source processing reached `archive_path()` instead of raising
the dirty-generation error.

GREEN after `5620c82`:

    .\.venv\Scripts\python.exe -m pytest tests\integration\test_prepare_event_pipeline.py -v

Result: `2 passed` in 5.74 seconds. Both CLI and direct preparation paths now
enforce the ruling, while the injected offline pipeline fixture explicitly
isolates itself from repository state.

Final re-review confirmed the Important direct-API provenance gap was resolved,
the compact manifest truthfully records generation commit `5620c82`, and no
Critical or Important issues remained. Its only Minor finding was that the
documented live smoke predated the final code commit; the opt-in smoke was
rerun after `5620c82` and passed in 11.94 seconds. Assessment: `Ready to merge:
Yes`.

## README and files changed

README now contains the exact Task 10 preparation command, explains the single
NEMDE plus selected MMSDM downloads, 49-interval diagnostics, compact fixture,
raw/cache Git exclusion, and `--no-download` behavior.

Task 10 changes:

- `README.md`
- `src/pec_lab/cli/prepare_event.py`
- `src/pec_lab/data/manifest.py`
- `src/pec_lab/data/mms.py`
- `src/pec_lab/domain/provenance.py`
- `src/pec_lab/historical/diagnostics.py`
- `tests/unit/test_diagnostics.py`
- `tests/unit/test_manifest.py`
- `tests/unit/test_mms.py`
- `tests/unit/test_prepare_event_cli.py`
- `tests/unit/test_scenario_builder.py`
- `tests/integration/test_real_aemo_catalog_smoke.py`
- seven compact live-contract fixtures under `tests/fixtures/mms/`
- `.superpowers/sdd/2026-08-13-milestone-1-event-ingestion/task-10-report.md`
- compact files under `scenarios/2024-07-28-sa-scarcity/2010/`

## Self-review

Plan compliance:

- Task 10 only; Tasks 1-9 were not redone.
- Python 3.11.9 was used from the existing `.venv`.
- TDD RED preceded the production fix.
- The live test matches the brief exactly and remains opt-in.
- The unchanged mechanical acceptance assertions were not weakened.
- The corrected fixture was validated separately before replacement.
- Normal and cached no-download workflows both completed.
- Strict full-tree equality remains unchanged.
- Dirty generation inputs are rejected at the real CLI freeze boundary.
- Git paths are resolved from the repository top level and unexpected Git
  failures are not treated as a clean checkout.
- The source manifest records the Nempy runtime version used for NEMDE parsing.
- README text matches the brief's usage and cache semantics.
- The progress ledger records Task 10 completion; no dependency,
  Python-version constraint, remote, or push was changed.

Code and scientific review:

- The fix is local to event diagnostics and uses price-side generator evidence
  rather than treating all null volume directions as generators.
- Explicit load price evidence does not admit a null volume row.
- Source bytes were downloaded and read, never edited.
- The selector remains deterministic and its bid-exposure metric remains
  explicitly ranking-only.
- No solver, counterfactual, pricing heuristic, calibration constant, or UI
  behavior was introduced.
- The fixture still records measured AEMO inputs/actuals only; reconstruction
  and validation remain `not_run`.

## Concerns

No Task 10 blocker remains. The frozen fixture is an ingestion and diagnostic
selection input, not a validated historical reconstruction; Milestone 2 must
perform the whole-NEM solve and validation before any PEC counterfactual claim.
The manifest deliberately records the latest committed generation-code state,
not invocation `HEAD`; later report or ledger commits therefore do not change
the frozen fixture's provenance bytes.
