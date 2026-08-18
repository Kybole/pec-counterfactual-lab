# Task 5 Report: Reconstruction orchestrator + CLI

## Summary

`src/pec_lab/historical/reconstruction.py` implements `ReconstructionConfig` and `reconstruct_historical(config, *, engine=None) -> Path` exactly per the brief: it calls `manifest.assert_clean_generation_inputs()` first (same module-attribute pattern as `event_loader`, so the established `pec_lab.data.manifest.*` monkeypatches work), reads the frozen `scenario.yaml` for the event day and selected interval, reuses `cache_root/solver/<day>/mms.db` when present or builds it via `build_solver_database` from the `SOLVER_MMS_TABLES` zips located through `mms_monthly_archive` + `archive_path`, solves through the `DispatchEngine` interface (default `NempyDispatchEngine` via a `_default_engine()` factory that tests substitute), and writes the six parquet outputs plus `solve_metadata.json` ONLY into `scenario_dir/model/`.

`src/pec_lab/cli/reconstruct.py` mirrors `prepare_event`'s CLI structure: `--scenario` (required), `--raw-root`, `--cache-root`, with `assert_clean_generation_inputs()` invoked in `main()` before any work, then prints the model dir and metadata.

Two small public helpers were added to `src/pec_lab/engine/nempy_engine.py` so provenance code never imports nempy directly: `nempy_version()` (importlib.metadata) and `xml_cache_file_name(cache_dir, interval_string)` (wraps nempy's `XMLCacheManager.get_file_name()`, returning the on-disk name — `_OCD` variant included — or the canonical plain `.loaded` name when absent; never downloads).

## scenario.yaml keys discovered (real frozen fixture, not guessed)

- `event_id`
- `window: {day: '2024-07-28', start: '17:00', end: '21:00', timezone: 'NEM UTC+10'}` — `window.day` is the event-day key used for the solver DB path, zip catalog lookups, and the XML cache dir (`cache_root/nemde/<day>/`, matching `event_loader`'s `config.cache_root / "nemde" / day.isoformat()` convention).
- `selected_interval: '2024-07-28T20:10:00+10:00'` — tz-aware ISO string parsed with `datetime.fromisoformat`; `HistoricalCaseSource.interval_string()` renders it as `2024/07/28 20:10:00`.
- `selector_version`, `historical_solver_status`, `pec_counterfactual_status` (present but not needed; the frozen yaml is never rewritten, so `historical_solver_status` stays `not_run` — flipping it would violate byte-identity of the frozen file).

## solve_metadata.json contents

interval string, solver name, nempy version, project commit (`generation_code_commit()`), sha256 of each of the 9 source zips (keyed by archive filename; recorded as `null` for any zip absent on the DB-reuse path rather than omitted or invented), XML cache file name for the interval, `over_constrained_rerun`, wall-clock `solve_seconds` (engine call only; excludes DB build), and `db_reused`.

## Freeze-compatibility findings (Step 2)

`_install_frozen_tree` did NOT tolerate extra dirs: `_same_tree` compared the complete recursive file+dir listings of staged vs target, so a scenario containing `model/` (or `validation/`) failed a freeze re-run with `FileExistsError` — confirmed by running the new regression test before the fix (TDD red). Minimal fix in `scenario_builder.py`: `_same_tree` now compares only frozen entries, ignoring top-level `model/` and `validation/` (`_GENERATED_OUTPUT_DIRS`) on both sides. Two regression tests added: a re-run with `model/` + `validation/` present passes and leaves those outputs byte-identical, and a *conflicting* frozen re-run still raises `FileExistsError` even with `model/` present. Edge case preserved: a target containing only generated outputs but no frozen files still conflicts (safe).

## Test results (exact)

- TDD red verified: `tests/unit/test_reconstruction.py` and `tests/integration/test_reconstruct_cli.py` failed collection with `ModuleNotFoundError` for the two new modules; `test_frozen_rerun_tolerates_model_and_validation_outputs` failed with `FileExistsError: Frozen scenario already exists with different bytes` (1 failed, 6 passed in the file). Tests unchanged after red.
- Focused green: `test_reconstruction.py` (4) + `test_scenario_builder.py` (7, incl. 2 new) + `test_reconstruct_cli.py` (4: 3 parametrized dirty-input rejections + offline happy path) + `test_nempy_engine.py` (7, unchanged behaviour after helper additions) = **22 passed** in 12.27s.
- Full offline suite `.venv\Scripts\python.exe -m pytest tests/unit tests/integration -q`: **133 passed, 1 skipped** in 125.78s. The skip is the pre-existing env-gated live-AEMO smoke test (`PEC_LAB_RUN_REAL_AEMO=1`). No collection errors from concurrent-task files; the validation module tests were present and passing.

## Real end-to-end verification (beyond the brief's required steps)

After committing (dirty-inputs gate requires committed generation inputs), ran `python -m pec_lab.cli.reconstruct --scenario scenarios/2024-07-28-sa-scarcity/2010` with default roots: exit 0 in ~97s (DB rebuilt from the 9 real zips, `db_reused: false`, solve 13.44s, CBC, `over_constrained_rerun: false`, `xml_cache_file: NEMSPDOutputs_2024072819400.loaded`, `project_commit: 0b6a8a36…`). `git status` on `scenarios/` shows only the new untracked `model/` — every frozen file byte-identical. Solved outputs reproduce Task 4's recorded (unvalidated) solution exactly: NSW1 299.99, QLD1 318.37, SA1 12500.44, TAS1 309.59, VIC1 299.50 $/MWh; V-SA +42.5, V-S-MNSP1 +169.5, VIC1-NSW1 +50.0, NSW1-QLD1 −35.0, BLNKVIC +215.2 MW; 1088 unit-dispatch rows, 50 FCAS rows, 904 generic sets. These remain model outputs, not validated facts (Task 6/8). The `model/` outputs and `data/cache/solver/2024-07-28/mms.db` are left untracked (reproducible artifacts; committing model outputs is a coordinator decision).

## Deviations

1. `nempy_version()` reads `importlib.metadata.version("nempy")` (same mechanism `manifest.build_source_manifest` already uses) rather than importing `nempy.__version__`; it is exposed from the engine module per the brief's stated preference.
2. `src/pec_lab/engine/nempy_engine.py` (a Task 4 file, not in this task's file list) gained the two public helpers above — required to keep nempy naming/version logic out of `historical/` per AGENTS.md rule 7. No existing engine behaviour changed; all 7 engine unit tests still pass.
3. Missing source zips on the DB-reuse path are recorded as `null` sha256 instead of failing the run; the DB-build path always has the zips (it just read them).
4. Rerunning `reconstruct_historical` overwrites `model/` (model outputs are not frozen artifacts); only the fixture files are immutability-protected.

## Reviewer notes

- `_GENERATED_OUTPUT_DIRS = {"model", "validation"}` in `scenario_builder.py` is the single place declaring which top-level scenario subdirs are downstream outputs; Task 6's validation writer inherits tolerance automatically.
- nempy's `get_file_name()` falls back to the `_OCD` name whenever the plain file is absent (its `elif path_name_OCD:` branch is always truthy); `xml_cache_file_name` normalises that back to the canonical plain name when neither exists so metadata never claims an `_OCD` file that isn't there.
- `solve_seconds` deliberately excludes the ~77s DB build; `db_reused` tells you whether that cost was paid in the run.
- The CLI happy-path test substitutes the engine by monkeypatching `pec_lab.historical.reconstruction._default_engine`; the reconstruct-level dirty test uses the established `pec_lab.data.manifest.assert_clean_generation_inputs` patch, and the CLI dirty test uses a real temp git repo, mirroring `test_prepare_event_cli.py`.
